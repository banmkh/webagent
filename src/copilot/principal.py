"""Who is calling: service/open callers (today's service-token gate) vs personal extension tokens.

Open-web extension plan rev 2 §3.1. Two triggers, both default off (§0b A1):
  1. COPILOT_EXTENSION_ENABLED — without it a `wa_pt_` bearer is just a wrong service token.
  2. a valid `wa_pt_` token — selects the personal Principal and the extension origin policy.
A personal principal NEVER gets `policy=None` (ui_origin.origin_policy_for).

Resolution:
  extension on + bearer starts with wa_pt_ →
      per-IP invalid-attempt throttle (10/min → 429) → token_store.verify (None → 401 invalid_token,
      same body for an unknown id and a wrong secret) → per-token rate limit (429) →
      Principal("personal", rec.user_ref, "ext:<token_id>", token_id)
  otherwise → the existing verify_service_token logic, verbatim → "service" or "open".

No import of copilot.app (the dependency is built by a factory the app injects into).
"""

from __future__ import annotations

import collections
import datetime as _dt
import threading
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Literal

from fastapi import Header, Request

from copilot.config import Config, load_config
from copilot.token_store import TOKEN_PREFIX

Kind = Literal["service", "open", "personal"]

INVALID_PER_IP_PER_MIN = 10
_MAX_KEYS = 10_000
EXT_SESSION_PREFIX = "ext:"


class PrincipalError(Exception):
    """Auth-boundary failure with an HTTP status and a stable error code."""

    def __init__(self, code: str, status: int, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Principal:
    kind: Kind
    user_ref: str = ""
    session_ref: str = ""
    token_id: str = ""


@dataclass(frozen=True)
class Identity:
    """What the chat / confirm / revise endpoints consume downstream."""

    user_ref: str
    session_ref: str
    roles: list[str] | None
    bearer: str | None
    authenticated: bool
    tools_allowed: bool
    policy: Any  # ui_origin.OriginPolicy | None (Any: no import cycle)


class _Window:
    """Sliding window (default 60 s) + UTC-day counter per key. In-process (single uvicorn worker)."""

    def __init__(self, span: float = 60.0) -> None:
        self.span = span
        self._minute: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)
        self._day: dict[str, tuple[str, int]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, per_min: int, per_day: int | None = None, now: float | None = None) -> str | None:
        """Record one hit; return None if allowed, else "minute" / "day"."""
        t = time.time() if now is None else now
        today = _dt.datetime.fromtimestamp(t, tz=_dt.timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            if len(self._minute) > _MAX_KEYS:  # bound memory under many distinct IPs/tokens
                for k in [k for k, v in self._minute.items() if not v or v[-1] <= t - self.span]:
                    del self._minute[k]
            q = self._minute[key]
            while q and q[0] <= t - self.span:
                q.popleft()
            if len(q) >= per_min:
                return "minute"
            if per_day is not None:
                day, n = self._day.get(key, (today, 0))
                if day != today:
                    day, n = today, 0
                if n >= per_day:
                    return "day"
                self._day[key] = (day, n + 1)
            q.append(t)
            return None

    def count(self, key: str, now: float | None = None) -> int:
        t = time.time() if now is None else now
        with self._lock:
            q = self._minute.get(key)
            if not q:
                return 0
            while q and q[0] <= t - self.span:
                q.popleft()
            return len(q)


class TokenRateLimiter:
    """Per-token limits (COPILOT_EXTENSION_RATE_PER_MIN / _PER_DAY) and the per-IP throttle on
    invalid personal tokens. 429 `rate_limited` either way."""

    def __init__(self) -> None:
        self._tokens = _Window()
        self._invalid = _Window()

    def check(self, token_id: str, cfg: Config | None = None, now: float | None = None) -> None:
        cfg = cfg or load_config()
        if self._tokens.hit(token_id, cfg.extension_rate_per_min, cfg.extension_rate_per_day, now) is not None:
            raise PrincipalError("rate_limited", 429, "Too many requests for this token")

    def invalid_blocked(self, ip: str, now: float | None = None) -> bool:
        return self._invalid.count(ip, now) >= INVALID_PER_IP_PER_MIN

    def record_invalid(self, ip: str, now: float | None = None) -> None:
        self._invalid.hit(ip, per_min=10**9, now=now)


def make_resolve_principal(
    verify_service_token: Callable[..., Awaitable[None]],
    *,
    count_rate: bool = True,
) -> Callable[..., Awaitable[Principal]]:
    """Build the FastAPI dependency. `verify_service_token(authorization)` is the app's existing
    gate, called verbatim for every non-personal caller. `count_rate=False` authenticates without
    spending the token's request budget (client telemetry); the invalid-token IP throttle still
    applies."""

    async def resolve_principal(
        request: Request,
        authorization: str = Header("", alias="Authorization"),
    ) -> Principal:
        cfg = load_config()
        bearer = authorization[len("Bearer "):] if authorization.startswith("Bearer ") else ""
        if cfg.extension_enabled and bearer.startswith(TOKEN_PREFIX):
            limiter: TokenRateLimiter = request.app.state.token_limiter
            ip = request.client.host if request.client else ""
            if limiter.invalid_blocked(ip):
                raise PrincipalError("rate_limited", 429, "Too many invalid tokens")
            rec = await request.app.state.token_store.verify(bearer)
            if rec is None:
                limiter.record_invalid(ip)
                raise PrincipalError("invalid_token", 401, "Unauthorized")
            if count_rate:
                limiter.check(rec.token_id, cfg)
            return Principal("personal", rec.user_ref, f"{EXT_SESSION_PREFIX}{rec.token_id}", rec.token_id)
        await verify_service_token(authorization)
        return Principal("service" if cfg.service_token else "open")

    return resolve_principal


def personal_identity(p: Principal, cfg: Config, *, at_confirm: bool = False) -> Identity:
    """Identity for a personal token: the token decides who and which session; the body cannot.
    No roles (None at confirm/revise), no forwarded bearer, no host tools, extension policy."""
    from copilot.ui_origin import origin_policy_for  # deferred: keeps principal importable alone

    return Identity(
        user_ref=p.user_ref,
        session_ref=p.session_ref,
        roles=None if at_confirm else [],
        bearer=None,
        authenticated=True,
        tools_allowed=False,
        policy=origin_policy_for(p, cfg),
    )


def legacy_identity(
    session_ref: str,
    user_ref: str,
    roles: list[str] | None,
    bearer: str | None,
    authenticated: bool,
    cfg: Config,
    p: Principal,
) -> Identity:
    """Wrap the values the existing (pre-extension) code path computed, unchanged."""
    from copilot.ui_origin import origin_policy_for

    return Identity(
        user_ref=user_ref,
        session_ref=session_ref,
        roles=roles,
        bearer=bearer,
        authenticated=authenticated,
        tools_allowed=True,
        policy=origin_policy_for(p, cfg),
    )


def reject_ext_session_ref(p: Principal, session_ref: str, cfg: Config) -> None:
    """Spoof guard: with the extension on, only a personal token may act in an `ext:` session
    (case-insensitive). Off → no change (plan C4)."""
    if cfg.extension_enabled and p.kind != "personal" and (session_ref or "").lower().startswith(EXT_SESSION_PREFIX):
        raise PrincipalError("invalid_session_ref", 422, "session_ref uses a reserved prefix")
