"""Extension accounts, guest identities, daily quota and server-side history (plan PR1b).

Identities (all carried by personal `wa_pt_` tokens from token_store.py):
  ext-user:<username>   an account (username + password, scrypt); larger quota; server history
  ext-guest:<uuid>      an anonymous device; small quota; no server history (kept client-side)

Passwords: hashlib.scrypt (N=2**14, r=8, p=1, 32-byte key, 16-byte salt), stored as
`scrypt$N$r$p$<salt b64>$<key b64>`; verify is constant-time and a dummy hash is checked for an
unknown username so timing does not reveal which usernames exist.

Quota: one counter row per (user_ref, UTC day): `messages` (new user messages — UI-loop
continuation steps are not counted; the per-token rate limit bounds them) and `cost_usd` (billed
OpenRouter spend). Guests also share a global daily spend cap.

History: account turns only, text capped, pruned after COPILOT_EXT_HISTORY_DAYS.

Mirrors profile_store.py / token_store.py: Protocols with in-memory (dev/test) and Postgres impls.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as _dt
import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass, replace
from typing import Any, Protocol

from copilot import db

ACCOUNT_PREFIX = "ext-user:"
GUEST_PREFIX = "ext-guest:"
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._@+-]{2,63}$")
PASSWORD_MIN, PASSWORD_MAX = 8, 128
HISTORY_TEXT_MAX = 4000
GLOBAL_GUEST_KEY = "ext-guest:*"

_N, _R, _P, _DKLEN = 2**14, 8, 1, 32


# ── Passwords ──────────────────────────────────────────────────────────────────


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, key_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, key = base64.b64decode(salt_b64), base64.b64decode(key_b64)
        got = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(key))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, key)


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def check_password_or_dummy(password: str, stored: str | None) -> bool:
    """Always runs one scrypt (against a dummy for an unknown user)."""
    ok = verify_password(password, stored or _DUMMY_HASH)
    return ok and stored is not None


def normalize_username(raw: str) -> str:
    return (raw or "").strip().lower()


def password_problem(password: Any) -> str | None:
    if not isinstance(password, str):
        return "password must be a string"
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        return f"password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters"
    if password.strip() != password or not password.strip():
        return "password must not start or end with whitespace"
    return None


# ── Records ────────────────────────────────────────────────────────────────────


def _now() -> _dt.datetime:
    return _dt.datetime.now(tz=_dt.timezone.utc)


def utc_day(now: _dt.datetime | None = None) -> str:
    return (now or _now()).strftime("%Y-%m-%d")


def next_reset(now: _dt.datetime | None = None) -> str:
    n = now or _now()
    return (n.replace(hour=0, minute=0, second=0, microsecond=0) + _dt.timedelta(days=1)).isoformat()


@dataclass(frozen=True)
class Account:
    id: str
    username: str
    pw_hash: str
    created_at: _dt.datetime
    daily_quota: int | None = None      # None → COPILOT_EXT_QUOTA_ACCOUNT
    disabled_at: _dt.datetime | None = None

    @property
    def user_ref(self) -> str:
        return ACCOUNT_PREFIX + self.username

    def public(self) -> dict:
        return {"id": self.id, "username": self.username, "created_at": self.created_at.isoformat(),
                "daily_quota": self.daily_quota, "disabled": self.disabled_at is not None}


class UsernameTaken(Exception):
    pass


class AccountStore(Protocol):
    async def create(self, username: str, password: str, daily_quota: int | None = None) -> Account: ...
    async def get(self, username: str) -> Account | None: ...
    async def list(self) -> list[Account]: ...
    async def update(self, username: str, *, daily_quota: Any = ..., disabled: bool | None = None,
                     password: str | None = None) -> Account | None: ...
    # quota
    async def usage(self, user_ref: str, day: str) -> tuple[int, float]: ...
    async def add_usage(self, user_ref: str, day: str, messages: int, cost_usd: float) -> None: ...
    async def usage_since(self, day: str) -> list[tuple[str, str, int, float]]: ...
    # history
    async def add_history(self, user_ref: str, role: str, text: str, meta: dict | None = None) -> None: ...
    async def history(self, user_ref: str, limit: int) -> list[dict]: ...
    async def clear_history(self, user_ref: str) -> int: ...
    async def prune_history(self, older_than: _dt.datetime) -> int: ...
    async def add_feedback(self, row: dict) -> None: ...
    async def feedback_count_since(self, user_ref: str, since: _dt.datetime) -> int: ...
    async def list_feedback(self, rating: str, since: _dt.datetime, limit: int) -> list[dict]: ...
    # 👎 context cases (copilot.feedback_cases)
    async def put_case(self, user_ref: str, turn_id: str, data: dict) -> None: ...
    async def get_case(self, user_ref: str, turn_id: str) -> dict | None: ...
    async def delete_case(self, user_ref: str, turn_id: str) -> int: ...
    async def delete_cases(self, user_ref: str) -> int: ...
    async def prune_cases(self, older_than: _dt.datetime) -> int: ...


class InMemoryAccountStore:
    def __init__(self) -> None:
        self._accounts: dict[str, Account] = {}
        self._usage: dict[tuple[str, str], tuple[int, float]] = {}
        self._history: list[dict] = []
        self._feedback: dict[tuple[str, str], dict] = {}
        self._cases: dict[tuple[str, str], dict] = {}
        self._lock = asyncio.Lock()

    async def create(self, username: str, password: str, daily_quota: int | None = None) -> Account:
        acc = Account(str(uuid.uuid4()), username, hash_password(password), _now(), daily_quota)
        async with self._lock:
            if username in self._accounts:
                raise UsernameTaken(username)
            self._accounts[username] = acc
        return acc

    async def get(self, username: str) -> Account | None:
        async with self._lock:
            return self._accounts.get(username)

    async def list(self) -> list[Account]:
        async with self._lock:
            return sorted(self._accounts.values(), key=lambda a: a.created_at)

    async def update(self, username, *, daily_quota=..., disabled=None, password=None):
        async with self._lock:
            acc = self._accounts.get(username)
            if acc is None:
                return None
            if daily_quota is not ...:
                acc = replace(acc, daily_quota=daily_quota)
            if disabled is not None:
                acc = replace(acc, disabled_at=_now() if disabled else None)
            if password is not None:
                acc = replace(acc, pw_hash=hash_password(password))
            self._accounts[username] = acc
            return acc

    async def usage(self, user_ref: str, day: str) -> tuple[int, float]:
        async with self._lock:
            return self._usage.get((user_ref, day), (0, 0.0))

    async def add_usage(self, user_ref: str, day: str, messages: int, cost_usd: float) -> None:
        async with self._lock:
            m, c = self._usage.get((user_ref, day), (0, 0.0))
            self._usage[(user_ref, day)] = (m + messages, c + cost_usd)

    async def usage_since(self, day: str) -> list[tuple[str, str, int, float]]:
        async with self._lock:
            return [(ref, d, m, c) for (ref, d), (m, c) in self._usage.items() if d >= day]

    async def add_history(self, user_ref: str, role: str, text: str, meta: dict | None = None) -> None:
        async with self._lock:
            self._history.append({"id": str(uuid.uuid4()), "user_ref": user_ref, "ts": _now(), "role": role,
                                  "text": text[:HISTORY_TEXT_MAX], "meta": meta or {}})

    async def history(self, user_ref: str, limit: int) -> list[dict]:
        async with self._lock:
            rows = [h for h in self._history if h["user_ref"] == user_ref]
        return [_hist_public(h) for h in rows[-limit:]]

    async def clear_history(self, user_ref: str) -> int:
        async with self._lock:
            before = len(self._history)
            self._history = [h for h in self._history if h["user_ref"] != user_ref]
            return before - len(self._history)

    async def prune_history(self, older_than: _dt.datetime) -> int:
        async with self._lock:
            before = len(self._history)
            self._history = [h for h in self._history if h["ts"] >= older_than]
            return before - len(self._history)

    async def add_feedback(self, row: dict) -> None:
        async with self._lock:
            self._feedback[(row["user_ref"], row["turn_id"])] = {**row, "ts": _now()}

    async def feedback_count_since(self, user_ref: str, since: _dt.datetime) -> int:
        async with self._lock:
            return sum(1 for r in self._feedback.values() if r["user_ref"] == user_ref and r["ts"] >= since)

    async def list_feedback(self, rating: str, since: _dt.datetime, limit: int) -> list[dict]:
        async with self._lock:
            rows = [r for r in self._feedback.values() if r["ts"] >= since and (not rating or r["rating"] == rating)]
            rows.sort(key=lambda r: r["ts"], reverse=True)
            return [{**_fb_public(r), "has_case": (r["user_ref"], r["turn_id"]) in self._cases} for r in rows[:limit]]

    async def put_case(self, user_ref: str, turn_id: str, data: dict) -> None:
        async with self._lock:
            self._cases[(user_ref, turn_id)] = {"data": data, "ts": _now()}

    async def get_case(self, user_ref: str, turn_id: str) -> dict | None:
        async with self._lock:
            c = self._cases.get((user_ref, turn_id))
            return {**c["data"], "ts": c["ts"].isoformat()} if c else None

    async def delete_case(self, user_ref: str, turn_id: str) -> int:
        async with self._lock:
            return 1 if self._cases.pop((user_ref, turn_id), None) else 0

    async def delete_cases(self, user_ref: str) -> int:
        async with self._lock:
            keys = [k for k in self._cases if k[0] == user_ref]
            for k in keys:
                del self._cases[k]
            return len(keys)

    async def prune_cases(self, older_than: _dt.datetime) -> int:
        async with self._lock:
            keys = [k for k, c in self._cases.items() if c["ts"] < older_than]
            for k in keys:
                del self._cases[k]
            return len(keys)


def _fb_public(r: dict) -> dict:
    ts = r["ts"]
    return {**{k: r[k] for k in FEEDBACK_COLS if k != "ts"}, "ts": ts.isoformat() if hasattr(ts, "isoformat") else ts}


FEEDBACK_COLS = ("user_ref", "turn_id", "rating", "reasons", "note", "origin", "outcome", "client_version", "ts")


def _hist_public(h: dict) -> dict:
    ts = h["ts"]
    return {"ts": ts.isoformat() if hasattr(ts, "isoformat") else ts, "role": h["role"], "text": h["text"],
            "meta": h.get("meta") or {}}


_ACOLS = "id, username, pw_hash, created_at, daily_quota, disabled_at"


class PgAccountStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    async def _q(self, sql: str, params: tuple = (), fetch: str = "") -> Any:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)
                if fetch == "one":
                    return await cur.fetchone()
                if fetch == "all":
                    return await cur.fetchall()
                return cur.rowcount

    @staticmethod
    def _acc(row: Any) -> Account | None:
        return Account(str(row[0]), row[1], row[2], row[3], row[4], row[5]) if row else None

    async def create(self, username: str, password: str, daily_quota: int | None = None) -> Account:
        acc = Account(str(uuid.uuid4()), username, hash_password(password), _now(), daily_quota)
        n = await self._q(
            f"INSERT INTO ext_account ({_ACOLS}) VALUES (%s, %s, %s, %s, %s, NULL) ON CONFLICT (username) DO NOTHING",
            (acc.id, acc.username, acc.pw_hash, acc.created_at, acc.daily_quota))
        if n == 0:
            raise UsernameTaken(username)
        return acc

    async def get(self, username: str) -> Account | None:
        return self._acc(await self._q(f"SELECT {_ACOLS} FROM ext_account WHERE username=%s", (username,), "one"))

    async def list(self) -> list[Account]:
        rows = await self._q(f"SELECT {_ACOLS} FROM ext_account ORDER BY created_at", (), "all")
        return [self._acc(r) for r in rows]

    async def update(self, username, *, daily_quota=..., disabled=None, password=None):
        sets, params = [], []
        if daily_quota is not ...:
            sets.append("daily_quota=%s")
            params.append(daily_quota)
        if disabled is not None:
            sets.append("disabled_at=" + ("now()" if disabled else "NULL"))
        if password is not None:
            sets.append("pw_hash=%s")
            params.append(hash_password(password))
        if sets:
            await self._q(f"UPDATE ext_account SET {', '.join(sets)} WHERE username=%s", (*params, username))
        return await self.get(username)

    async def usage(self, user_ref: str, day: str) -> tuple[int, float]:
        row = await self._q("SELECT messages, cost_usd FROM ext_usage WHERE user_ref=%s AND day=%s", (user_ref, day), "one")
        return (int(row[0]), float(row[1])) if row else (0, 0.0)

    async def add_usage(self, user_ref: str, day: str, messages: int, cost_usd: float) -> None:
        await self._q(
            "INSERT INTO ext_usage (user_ref, day, messages, cost_usd) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (user_ref, day) DO UPDATE SET messages = ext_usage.messages + EXCLUDED.messages, "
            "cost_usd = ext_usage.cost_usd + EXCLUDED.cost_usd",
            (user_ref, day, messages, cost_usd))

    async def usage_since(self, day: str) -> list[tuple[str, str, int, float]]:
        rows = await self._q("SELECT user_ref, day, messages, cost_usd FROM ext_usage WHERE day >= %s", (day,), "all")
        return [(r[0], r[1], int(r[2]), float(r[3])) for r in rows]

    async def add_history(self, user_ref: str, role: str, text: str, meta: dict | None = None) -> None:
        from psycopg.types.json import Json

        await self._q("INSERT INTO ext_history (id, user_ref, role, text, meta) VALUES (%s, %s, %s, %s, %s)",
                      (str(uuid.uuid4()), user_ref, role, text[:HISTORY_TEXT_MAX], Json(meta or {})))

    async def history(self, user_ref: str, limit: int) -> list[dict]:
        rows = await self._q(
            "SELECT ts, role, text, meta FROM (SELECT ts, role, text, meta FROM ext_history WHERE user_ref=%s "
            "ORDER BY ts DESC LIMIT %s) t ORDER BY ts", (user_ref, limit), "all")
        return [_hist_public({"ts": r[0], "role": r[1], "text": r[2], "meta": r[3]}) for r in rows]

    async def clear_history(self, user_ref: str) -> int:
        return await self._q("DELETE FROM ext_history WHERE user_ref=%s", (user_ref,))

    async def prune_history(self, older_than: _dt.datetime) -> int:
        return await self._q("DELETE FROM ext_history WHERE ts < %s", (older_than,))

    async def add_feedback(self, row: dict) -> None:
        from psycopg.types.json import Json

        await self._q(
            "INSERT INTO ext_feedback (user_ref, turn_id, rating, reasons, note, origin, outcome, client_version) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (user_ref, turn_id) DO UPDATE SET "
            "rating=EXCLUDED.rating, reasons=EXCLUDED.reasons, note=EXCLUDED.note, origin=EXCLUDED.origin, "
            "outcome=EXCLUDED.outcome, client_version=EXCLUDED.client_version, ts=now()",
            (row["user_ref"], row["turn_id"], row["rating"], Json(row["reasons"]), row["note"], row["origin"],
             row["outcome"], row["client_version"]))

    async def feedback_count_since(self, user_ref: str, since: _dt.datetime) -> int:
        row = await self._q("SELECT count(*) FROM ext_feedback WHERE user_ref=%s AND ts >= %s", (user_ref, since), "one")
        return int(row[0]) if row else 0

    async def list_feedback(self, rating: str, since: _dt.datetime, limit: int) -> list[dict]:
        cols = ", ".join("f." + c for c in FEEDBACK_COLS)
        rows = await self._q(
            f"SELECT {cols}, (c.turn_id IS NOT NULL) FROM ext_feedback f LEFT JOIN ext_feedback_case c "
            "ON c.user_ref = f.user_ref AND c.turn_id = f.turn_id "
            "WHERE f.ts >= %s AND (%s = '' OR f.rating = %s) ORDER BY f.ts DESC LIMIT %s",
            (since, rating, rating, limit), "all")
        return [{**_fb_public(dict(zip(FEEDBACK_COLS, r))), "has_case": bool(r[-1])} for r in rows]

    async def put_case(self, user_ref: str, turn_id: str, data: dict) -> None:
        from psycopg.types.json import Json

        await self._q(
            "INSERT INTO ext_feedback_case (user_ref, turn_id, data) VALUES (%s, %s, %s) "
            "ON CONFLICT (user_ref, turn_id) DO UPDATE SET data=EXCLUDED.data, ts=now()",
            (user_ref, turn_id, Json(data)))

    async def get_case(self, user_ref: str, turn_id: str) -> dict | None:
        row = await self._q("SELECT data, ts FROM ext_feedback_case WHERE user_ref=%s AND turn_id=%s",
                            (user_ref, turn_id), "one")
        return {**row[0], "ts": row[1].isoformat()} if row else None

    async def delete_case(self, user_ref: str, turn_id: str) -> int:
        return await self._q("DELETE FROM ext_feedback_case WHERE user_ref=%s AND turn_id=%s", (user_ref, turn_id))

    async def delete_cases(self, user_ref: str) -> int:
        return await self._q("DELETE FROM ext_feedback_case WHERE user_ref=%s", (user_ref,))

    async def prune_cases(self, older_than: _dt.datetime) -> int:
        return await self._q("DELETE FROM ext_feedback_case WHERE ts < %s", (older_than,))
