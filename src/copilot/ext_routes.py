"""Extension account endpoints + quota enforcement (plan PR1b).

Public (only with COPILOT_EXTENSION_ENABLED; otherwise FastAPI's default 404 before anything else):
  POST   /v1/ext/register  {username, password, invite_code?, device_label?} → 201 token (COPILOT_EXT_SIGNUP)
  POST   /v1/ext/login     {username, password, device_label?}               → token
  POST   /v1/ext/guest     {device_label?}                                   → guest token (COPILOT_EXT_GUEST_ENABLED)
  POST   /v1/ext/logout    (personal bearer)                                 → revokes this token
  GET    /v1/ext/me        (personal bearer)                                 → identity + today's quota
  GET    /v1/ext/history   (account bearer)  ?limit=                         → server-side turns
  DELETE /v1/ext/history   (account bearer)                                  → erase them
Admin (service token):
  GET    /v1/admin/ext/accounts
  POST   /v1/admin/ext/accounts            {username, password?, daily_quota?} (generated password shown once)
  PATCH  /v1/admin/ext/accounts/{username} {daily_quota?, disabled?, password?} (disable/password → revoke tokens)

Abuse limits: registrations 5/IP/hour; failed logins 10 per IP and 10 per username per 15 min;
guest tokens COPILOT_EXT_GUEST_MINTS_PER_IP_DAY per IP per UTC day (persisted). Wrong username and
wrong password give the same 401 `invalid_credentials` after one scrypt either way.
"""

from __future__ import annotations

import datetime as _dt
import hmac
import json
import secrets
import uuid
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from copilot import trace
from copilot.accounts import (
    ACCOUNT_PREFIX,
    GLOBAL_GUEST_KEY,
    GUEST_PREFIX,
    USERNAME_RE,
    UsernameTaken,
    check_password_or_dummy,
    next_reset,
    normalize_username,
    password_problem,
    utc_day,
)
from copilot.config import Config, load_config
from copilot.principal import Principal, PrincipalError, _Window
from copilot.token_store import MAX_LABEL

REGISTER_PER_IP_HOUR = 5
LOGIN_FAILS_PER_15MIN = 10
HISTORY_LIMIT_MAX = 500


class ExtLimits:
    """In-process abuse windows: registrations per IP per hour, failed logins per 15 min."""

    def __init__(self) -> None:
        self.register = _Window(span=3600)
        self.login_fail = _Window(span=900)


def _err(code: str, message: str, status: int, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, **extra}})


async def _json(request: Request) -> dict | None:
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _label(body: dict) -> str:
    raw = body.get("device_label", "")
    return raw[:MAX_LABEL] if isinstance(raw, str) else ""


# ── quota (used by app.py around /v1/chat) ─────────────────────────────────────


def is_guest(user_ref: str) -> bool:
    return user_ref.startswith(GUEST_PREFIX)


async def quota_limit(store: Any, user_ref: str, cfg: Config) -> int:
    if is_guest(user_ref):
        return cfg.ext_quota_guest
    if user_ref.startswith(ACCOUNT_PREFIX):
        acc = await store.get(user_ref[len(ACCOUNT_PREFIX):])
        if acc is not None and acc.daily_quota is not None:
            return acc.daily_quota
    return cfg.ext_quota_account


async def quota_status(store: Any, user_ref: str, cfg: Config) -> dict:
    used, cost = await store.usage(user_ref, utc_day())
    return {"limit": await quota_limit(store, user_ref, cfg), "used": used, "resets_at": next_reset()}


async def check_quota(store: Any, p: Principal, cfg: Config, new_message: bool) -> None:
    """Raise 429 before any work when a NEW user message would exceed the daily quota, or when all
    guests together have spent the shared daily budget. UI-loop continuation steps (requests that
    carry tool_results) are not counted — the per-token rate limit and the step cap bound them."""
    if not new_message:
        return
    status = await quota_status(store, p.user_ref, cfg)
    if status["used"] >= status["limit"]:
        raise PrincipalError("quota_exceeded", 429, f"Daily limit reached; resets at {status['resets_at']}")
    if is_guest(p.user_ref):
        _, spent = await store.usage(GLOBAL_GUEST_KEY, utc_day())
        if spent >= cfg.ext_guest_daily_cost_usd:
            raise PrincipalError("guest_budget_exhausted", 429,
                                 "Free usage is exhausted for today; sign in or try again tomorrow")


async def record_usage(store: Any, p: Principal, new_message: bool, cost_usd: float) -> None:
    day = utc_day()
    await store.add_usage(p.user_ref, day, 1 if new_message else 0, cost_usd)
    if is_guest(p.user_ref):
        await store.add_usage(GLOBAL_GUEST_KEY, day, 0, cost_usd)


async def record_history(store: Any, p: Principal, user_text: str | None, result: Any, cfg: Config) -> None:
    """Accounts only. The user's message on a new turn; the assistant's outcome whenever the loop
    stops (anything but an `execute` step descriptor). Never fill values or snapshots."""
    if not p.user_ref.startswith(ACCOUNT_PREFIX):
        return
    if user_text is not None:
        # Secret-looking strings (password phrases, card numbers, keys, JWTs) are masked before they
        # are persisted, with the same masker the trace uses.
        await store.add_history(p.user_ref, "user", trace.mask_text(user_text))
    if result is not None and getattr(result, "status", "") != "execute":
        text = result.answer or result.question or (f"[{result.refusal_code}]" if result.refusal_code else "")
        if result.plan and not text:
            ui = (result.plan or {}).get("ui") or {}
            text = f"[confirm {ui.get('tool') or result.plan.get('action_name', '')}]"
        await store.add_history(p.user_ref, "assistant", trace.mask_text(text or f"[{result.status}]"),
                                {"status": result.status, "refusal_code": result.refusal_code or ""})
    await store.prune_history(_dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(days=cfg.ext_history_days))


# ── routers ────────────────────────────────────────────────────────────────────


def _token_body(rec: Any, plaintext: str, kind: str, username: str | None, quota: dict) -> dict:
    return {"token": plaintext, "token_id": rec.token_id, "kind": kind, "username": username,
            "expires_at": rec.expires_at.isoformat() if rec.expires_at else None, "quota": quota}


def build_ext_router(resolve_principal: Callable[..., Awaitable[Principal]]) -> APIRouter:
    async def gate() -> None:
        if not load_config().extension_enabled:
            raise HTTPException(status_code=404)

    router = APIRouter(prefix="/v1/ext", dependencies=[Depends(gate)])

    async def issue(request: Request, user_ref: str, label: str, ttl: int, kind: str, username: str | None,
                    status: int = 200) -> JSONResponse:
        cfg = load_config()
        rec, plaintext = await request.app.state.token_store.create(user_ref, label, ttl)
        quota = await quota_status(request.app.state.account_store, user_ref, cfg)
        trace.update(user=user_ref)
        trace.event(f"ext.{kind}_token_issued", meta={"token_id": rec.token_id})
        return JSONResponse(status_code=status, content=_token_body(rec, plaintext, kind, username, quota),
                            headers={"Cache-Control": "no-store"})

    @router.post("/register")
    async def register(request: Request) -> JSONResponse:
        cfg = load_config()
        if cfg.ext_signup == "off":
            return _err("signup_disabled", "Registration is closed; ask the administrator for an account", 403)
        body = await _json(request)
        if body is None:
            return _err("invalid_request", "body must be a JSON object", 400)
        limits: ExtLimits = request.app.state.ext_limits
        ip = _ip(request)
        if limits.register.count(ip) >= REGISTER_PER_IP_HOUR:
            return _err("rate_limited", "Too many registrations from this network", 429)
        if cfg.ext_signup == "invite":
            code = body.get("invite_code", "")
            if not isinstance(code, str) or not hmac.compare_digest(code.encode(), cfg.ext_invite_code.encode()):
                return _err("invalid_invite", "Invite code is not valid", 403)
        username = normalize_username(body.get("username", "") if isinstance(body.get("username"), str) else "")
        if not USERNAME_RE.match(username):
            return _err("invalid_username", "username: 3-64 chars, a-z 0-9 . _ @ + - , starting with a letter or digit", 400)
        problem = password_problem(body.get("password"))
        if problem:
            return _err("invalid_password", problem, 400)
        limits.register.hit(ip, per_min=10**9)
        try:
            await request.app.state.account_store.create(username, body["password"])
        except UsernameTaken:
            return _err("username_taken", "That username is taken", 409)
        trace.event("ext.account_registered", content={"username": username})
        return await issue(request, ACCOUNT_PREFIX + username, _label(body), cfg.extension_token_ttl_days,
                           "account", username, status=201)

    @router.post("/login")
    async def login(request: Request) -> JSONResponse:
        cfg = load_config()
        body = await _json(request)
        if body is None:
            return _err("invalid_request", "body must be a JSON object", 400)
        limits: ExtLimits = request.app.state.ext_limits
        ip = _ip(request)
        username = normalize_username(body.get("username", "") if isinstance(body.get("username"), str) else "")
        if (limits.login_fail.count(ip) >= LOGIN_FAILS_PER_15MIN
                or limits.login_fail.count("u:" + username) >= LOGIN_FAILS_PER_15MIN):
            return _err("rate_limited", "Too many failed sign-ins; wait 15 minutes", 429)
        password = body.get("password") if isinstance(body.get("password"), str) else ""
        acc = await request.app.state.account_store.get(username) if USERNAME_RE.match(username) else None
        ok = check_password_or_dummy(password, acc.pw_hash if acc else None)
        if not ok or acc is None or acc.disabled_at is not None:
            limits.login_fail.hit(ip, per_min=10**9)
            limits.login_fail.hit("u:" + username, per_min=10**9)
            trace.event("ext.login_failed", content={"username": username})
            return _err("invalid_credentials", "Wrong username or password", 401)
        return await issue(request, acc.user_ref, _label(body), cfg.extension_token_ttl_days, "account", username)

    @router.post("/guest")
    async def guest(request: Request) -> JSONResponse:
        cfg = load_config()
        if not cfg.ext_guest_enabled:
            return _err("guest_disabled", "Guest access is off; please sign in", 403)
        body = await _json(request) or {}
        store = request.app.state.account_store
        key = "guest-mint:" + _ip(request)
        minted, _ = await store.usage(key, utc_day())
        if minted >= cfg.ext_guest_mints_per_ip_day:
            return _err("rate_limited", "Too many guest sessions from this network today; please sign in", 429)
        await store.add_usage(key, utc_day(), 1, 0.0)
        return await issue(request, GUEST_PREFIX + str(uuid.uuid4()), _label(body), cfg.ext_guest_token_ttl_days,
                           "guest", None)

    def _personal(p: Principal) -> None:
        if p.kind != "personal":
            raise PrincipalError("personal_token_required", 401, "Sign in from the extension")

    @router.post("/logout")
    async def logout(request: Request, p: Principal = Depends(resolve_principal)) -> Response:
        _personal(p)
        await request.app.state.token_store.revoke(p.token_id)
        trace.event("ext.logout", meta={"token_id": p.token_id})
        return Response(status_code=204)

    @router.get("/me")
    async def me(request: Request, p: Principal = Depends(resolve_principal)) -> JSONResponse:
        _personal(p)
        kind = "guest" if is_guest(p.user_ref) else "account"
        username = p.user_ref[len(ACCOUNT_PREFIX):] if kind == "account" else None
        quota = await quota_status(request.app.state.account_store, p.user_ref, load_config())
        return JSONResponse(content={"kind": kind, "username": username, "quota": quota,
                                     "history": kind == "account"})

    @router.get("/history")
    async def history(request: Request, limit: int = 100, p: Principal = Depends(resolve_principal)) -> JSONResponse:
        _personal(p)
        if not p.user_ref.startswith(ACCOUNT_PREFIX):
            return _err("history_requires_account", "Sign in to keep history across devices", 403)
        rows = await request.app.state.account_store.history(p.user_ref, max(1, min(HISTORY_LIMIT_MAX, limit)))
        return JSONResponse(content={"turns": rows}, headers={"Cache-Control": "no-store"})

    @router.delete("/history")
    async def clear_history(request: Request, p: Principal = Depends(resolve_principal)) -> JSONResponse:
        _personal(p)
        if not p.user_ref.startswith(ACCOUNT_PREFIX):
            return _err("history_requires_account", "Guests have no server history", 403)
        n = await request.app.state.account_store.clear_history(p.user_ref)
        trace.event("ext.history_cleared", meta={"deleted": n})
        return JSONResponse(content={"deleted": n})

    return router


def build_admin_router(verify_admin_token: Callable[..., Awaitable[None]]) -> APIRouter:
    async def gate(authorization: str = Header("", alias="Authorization")) -> None:
        if not load_config().extension_enabled:
            raise HTTPException(status_code=404)
        await verify_admin_token(authorization)

    router = APIRouter(prefix="/v1/admin/ext/accounts", dependencies=[Depends(gate)])

    @router.get("")
    async def list_accounts(request: Request) -> JSONResponse:
        rows = await request.app.state.account_store.list()
        return JSONResponse(content={"accounts": [a.public() for a in rows]})

    @router.post("")
    async def create(request: Request) -> JSONResponse:
        body = await _json(request)
        if body is None:
            return _err("invalid_request", "body must be a JSON object", 400)
        username = normalize_username(body.get("username", "") if isinstance(body.get("username"), str) else "")
        if not USERNAME_RE.match(username):
            return _err("invalid_username", "username: 3-64 chars, a-z 0-9 . _ @ + -", 400)
        generated = None
        password = body.get("password")
        if password is None:
            password = generated = secrets.token_urlsafe(12)
        problem = password_problem(password)
        if problem:
            return _err("invalid_password", problem, 400)
        quota = body.get("daily_quota")
        if quota is not None and (not isinstance(quota, int) or isinstance(quota, bool) or not 0 <= quota <= 100000):
            return _err("invalid_request", "daily_quota must be an integer in [0, 100000] or null", 400)
        try:
            acc = await request.app.state.account_store.create(username, password, quota)
        except UsernameTaken:
            return _err("username_taken", "That username is taken", 409)
        trace.event("admin.account_created", content={"username": username})
        out = acc.public()
        if generated:
            out["password"] = generated  # shown once
        return JSONResponse(status_code=201, content=out, headers={"Cache-Control": "no-store"})

    @router.patch("/{username}")
    async def update(username: str, request: Request) -> JSONResponse:
        body = await _json(request)
        if body is None:
            return _err("invalid_request", "body must be a JSON object", 400)
        store = request.app.state.account_store
        username = normalize_username(username)
        kwargs: dict[str, Any] = {}
        if "daily_quota" in body:
            q = body["daily_quota"]
            if q is not None and (not isinstance(q, int) or isinstance(q, bool) or not 0 <= q <= 100000):
                return _err("invalid_request", "daily_quota must be an integer in [0, 100000] or null", 400)
            kwargs["daily_quota"] = q
        if "disabled" in body:
            if not isinstance(body["disabled"], bool):
                return _err("invalid_request", "disabled must be a boolean", 400)
            kwargs["disabled"] = body["disabled"]
        if "password" in body:
            problem = password_problem(body["password"])
            if problem:
                return _err("invalid_password", problem, 400)
            kwargs["password"] = body["password"]
        acc = await store.update(username, **kwargs)
        if acc is None:
            return _err("not_found", "No such account", 404)
        revoked = 0
        if kwargs.get("disabled") or "password" in kwargs:
            revoked = await request.app.state.token_store.revoke_user(acc.user_ref)
        trace.event("admin.account_updated", meta={"revoked_tokens": revoked, "fields": sorted(kwargs)},
                    content={"username": username})
        return JSONResponse(content={**acc.public(), "revoked_tokens": revoked})

    return router
