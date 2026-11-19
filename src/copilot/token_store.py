"""Personal extension tokens (open-web extension plan rev 2, §3.2).

Format: `wa_pt_<token_id: 12 hex>_<secret: token_urlsafe(32), 43 chars>`. Only sha256(secret) is
stored; the plaintext is returned ONCE by `create` and never logged (logs carry `token_id` only).
`verify` = regex → lookup by id → constant-time hash compare → not revoked → not expired, and it
returns None for every failure so callers can answer an unknown id and a wrong secret identically.

Mirrors profile_store.py: a Protocol with an in-memory dev/test impl and a Postgres impl using
short-lived async psycopg connections (verify is uncached by design — revocation is immediate).
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, replace
from typing import Protocol

from copilot import db

TOKEN_PREFIX = "wa_pt_"
TOKEN_RE = re.compile(r"^wa_pt_([0-9a-f]{12})_([A-Za-z0-9_-]{43})$")
USER_REF_RE = re.compile(r"^[A-Za-z0-9._@:-]{1,128}$")
USER_REF_PREFIX = "ext-user:"
MAX_LABEL = 80


@dataclass(frozen=True)
class TokenRecord:
    token_id: str
    token_hash: str
    user_ref: str
    label: str
    created_at: _dt.datetime
    expires_at: _dt.datetime | None
    revoked_at: _dt.datetime | None = None

    def public(self) -> dict:
        """Listing view: never the hash or the secret."""
        return {
            "token_id": self.token_id,
            "user_ref": self.user_ref,
            "label": self.label,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "revoked": self.revoked_at is not None,
        }


def _now() -> _dt.datetime:
    return _dt.datetime.now(tz=_dt.timezone.utc)


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


def new_token() -> tuple[str, str, str]:
    """(token_id, secret, plaintext)."""
    token_id = secrets.token_hex(6)
    secret = secrets.token_urlsafe(32)  # 43 url-safe chars
    return token_id, secret, f"{TOKEN_PREFIX}{token_id}_{secret}"


def split_token(token: str) -> tuple[str, str] | None:
    m = TOKEN_RE.match(token or "")
    return (m.group(1), m.group(2)) if m else None


def _valid(rec: TokenRecord | None, secret: str, now: _dt.datetime) -> bool:
    # Always run the digest compare (against a dummy when the id is unknown) so timing does not
    # reveal whether a token id exists.
    expected = rec.token_hash if rec is not None else "0" * 64
    ok = hmac.compare_digest(_hash(secret), expected)
    if rec is None or not ok or rec.revoked_at is not None:
        return False
    return rec.expires_at is None or rec.expires_at > now


def _new_record(user_ref: str, label: str, ttl_days: int | None) -> tuple[TokenRecord, str]:
    token_id, secret, plaintext = new_token()
    now = _now()
    rec = TokenRecord(
        token_id=token_id,
        token_hash=_hash(secret),
        user_ref=user_ref,
        label=label[:MAX_LABEL],
        created_at=now,
        expires_at=(now + _dt.timedelta(days=ttl_days)) if ttl_days else None,
    )
    return rec, plaintext


class ExtensionTokenStore(Protocol):
    async def create(self, user_ref: str, label: str, ttl_days: int | None) -> tuple[TokenRecord, str]: ...
    async def verify(self, token: str) -> TokenRecord | None: ...
    async def list(self) -> list[TokenRecord]: ...
    async def revoke(self, token_id: str) -> bool: ...
    async def revoke_user(self, user_ref: str) -> int: ...


class InMemoryExtensionTokenStore:
    """Dev/test store. Single-process; tokens are lost on restart."""

    def __init__(self) -> None:
        self._rows: dict[str, TokenRecord] = {}
        self._lock = asyncio.Lock()

    async def create(self, user_ref: str, label: str, ttl_days: int | None) -> tuple[TokenRecord, str]:
        rec, plaintext = _new_record(user_ref, label, ttl_days)
        async with self._lock:
            self._rows[rec.token_id] = rec
        return rec, plaintext

    async def verify(self, token: str) -> TokenRecord | None:
        parts = split_token(token)
        if parts is None:
            return None
        token_id, secret = parts
        async with self._lock:
            rec = self._rows.get(token_id)
        return rec if _valid(rec, secret, _now()) else None

    async def list(self) -> list[TokenRecord]:
        async with self._lock:
            return sorted(self._rows.values(), key=lambda r: r.created_at, reverse=True)

    async def revoke(self, token_id: str) -> bool:
        async with self._lock:
            rec = self._rows.get(token_id)
            if rec is None:
                return False
            if rec.revoked_at is None:
                self._rows[token_id] = replace(rec, revoked_at=_now())
            return True

    async def revoke_user(self, user_ref: str) -> int:
        """Revoke every live token of one identity (account disabled / password changed)."""
        n = 0
        async with self._lock:
            for tid, rec in list(self._rows.items()):
                if rec.user_ref == user_ref and rec.revoked_at is None:
                    self._rows[tid] = replace(rec, revoked_at=_now())
                    n += 1
        return n


_COLS = "token_id, token_hash, user_ref, label, created_at, expires_at, revoked_at"


class PgExtensionTokenStore:
    """Postgres store (table `extension_token`, see db.SCHEMA_SQL). Uncached verify: a revoke or
    expiry takes effect on the very next request, across workers."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    async def create(self, user_ref: str, label: str, ttl_days: int | None) -> tuple[TokenRecord, str]:
        rec, plaintext = _new_record(user_ref, label, ttl_days)
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    f"INSERT INTO extension_token ({_COLS}) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (rec.token_id, rec.token_hash, rec.user_ref, rec.label, rec.created_at, rec.expires_at, None),
                )
        return rec, plaintext

    async def _get(self, token_id: str) -> TokenRecord | None:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(f"SELECT {_COLS} FROM extension_token WHERE token_id=%s", (token_id,))
                row = await cur.fetchone()
        return TokenRecord(*row) if row else None

    async def verify(self, token: str) -> TokenRecord | None:
        parts = split_token(token)
        if parts is None:
            return None
        token_id, secret = parts
        rec = await self._get(token_id)
        return rec if _valid(rec, secret, _now()) else None

    async def list(self) -> list[TokenRecord]:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(f"SELECT {_COLS} FROM extension_token ORDER BY created_at DESC")
                rows = await cur.fetchall()
        return [TokenRecord(*r) for r in rows]

    async def revoke(self, token_id: str) -> bool:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE extension_token SET revoked_at = COALESCE(revoked_at, now()) WHERE token_id=%s",
                    (token_id,),
                )
                return cur.rowcount > 0

    async def revoke_user(self, user_ref: str) -> int:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE extension_token SET revoked_at = now() WHERE user_ref=%s AND revoked_at IS NULL",
                    (user_ref,),
                )
                return cur.rowcount
