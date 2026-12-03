"""People who manage the extension's users at /admin/users: sign-in, sessions, password rules.

Separate from extension accounts on purpose: a `wa_pt_` token or an extension password never opens
the admin page, and an admin password never opens the extension. An admin is created or reset only
on the server:  `python -m copilot.admin_users set <username>`  (prints a random password once; it
must be changed at the first sign-in, and every open session of that admin ends).

Sessions: a random 256-bit value in an HttpOnly cookie; only its sha256 is stored; 8 hours, no
renewal; ended by sign-out and by any password change. Passwords use accounts.hash_password (scrypt).
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import difflib
import hashlib
import re
import secrets
import sys
from dataclasses import dataclass
from typing import Any, Protocol

from copilot import db
from copilot.accounts import USERNAME_RE, hash_password, normalize_username, password_problem

SESSION_HOURS = 8
ADMIN_PASSWORD_MIN = 12
SIMILAR_MAX = 0.6
_COMMON = ("password", "passw0rd", "matkhau", "qwertyuiop", "123456789012", "administrator", "iloveyou", "letmein", "welcome",
           "abcdefghijkl", "111111111111", "000000000000")


def _now() -> _dt.datetime:
    return _dt.datetime.now(tz=_dt.timezone.utc)


def _plain(s: str) -> str:
    """Lower case, common letter swaps undone, only letters and digits: "W3b-Agent!" → "webagent"."""
    return re.sub(r"[\W_]+", "", s.lower().translate(str.maketrans("013457@$", "oieastas")))


def too_similar(password: str, other: str) -> bool:
    a, b = _plain(password), _plain(other)
    if len(b) < 3 or not a:
        return False
    # The other word makes up most of the password, or the two are nearly the same text.
    return (b in a and len(b) >= 0.4 * len(a)) or difflib.SequenceMatcher(None, a, b).ratio() >= SIMILAR_MAX


def admin_password_problem(password: Any, username: str, old: str = "") -> str | None:
    problem = password_problem(password)
    if problem:
        return problem
    if len(password) < ADMIN_PASSWORD_MIN:
        return f"password must be at least {ADMIN_PASSWORD_MIN} characters"
    if len(set(password)) < 6:
        return "password repeats too few characters"
    if too_similar(password, username) or any(too_similar(password, w) for w in ("webagent", "copilot", "helpdesk")):
        return "password is too similar to the username or the product name"
    if old and too_similar(password, old):
        return "password is too similar to the old one"
    if any(too_similar(password, w) for w in _COMMON):
        return "password is too common"
    return None


def generate_password(username: str = "") -> str:
    while True:
        p = secrets.token_urlsafe(18)  # 24 characters, 144 bits
        if admin_password_problem(p, username) is None:
            return p


@dataclass(frozen=True)
class Admin:
    username: str
    pw_hash: str
    must_change: bool


def _hash(session: str) -> str:
    return hashlib.sha256(session.encode("utf-8")).hexdigest()


class AdminStore(Protocol):
    async def get(self, username: str) -> Admin | None: ...
    async def set_password(self, username: str, password: str, must_change: bool) -> None: ...
    async def open_session(self, username: str) -> str: ...
    async def session_admin(self, session: str) -> Admin | None: ...
    async def close_session(self, session: str) -> None: ...


class InMemoryAdminStore:
    def __init__(self) -> None:
        self._admins: dict[str, Admin] = {}
        self._sessions: dict[str, tuple[str, _dt.datetime]] = {}

    async def get(self, username: str) -> Admin | None:
        return self._admins.get(username)

    async def set_password(self, username: str, password: str, must_change: bool) -> None:
        self._admins[username] = Admin(username, hash_password(password), must_change)
        self._sessions = {h: s for h, s in self._sessions.items() if s[0] != username}

    async def open_session(self, username: str) -> str:
        session = secrets.token_urlsafe(32)
        self._sessions = {h: s for h, s in self._sessions.items() if s[1] > _now()}
        self._sessions[_hash(session)] = (username, _now() + _dt.timedelta(hours=SESSION_HOURS))
        return session

    async def session_admin(self, session: str) -> Admin | None:
        row = self._sessions.get(_hash(session))
        return self._admins.get(row[0]) if row and row[1] > _now() else None

    async def close_session(self, session: str) -> None:
        self._sessions.pop(_hash(session), None)


class PgAdminStore:
    """Tables `admin_user` and `admin_session` (db.SCHEMA_SQL)."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    async def _q(self, *statements: tuple[str, tuple]) -> Any:
        """Run the statements in one transaction; the first row of the last one, if it returns rows."""
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                for sql, params in statements:
                    await cur.execute(sql, params)
                return await cur.fetchone() if cur.description else None

    async def get(self, username: str) -> Admin | None:
        row = await self._q(("SELECT username, pw_hash, must_change FROM admin_user WHERE username=%s", (username,)))
        return Admin(*row) if row else None

    async def set_password(self, username: str, password: str, must_change: bool) -> None:
        await self._q(
            ("INSERT INTO admin_user (username, pw_hash, must_change) VALUES (%s, %s, %s) ON CONFLICT (username) "
             "DO UPDATE SET pw_hash=EXCLUDED.pw_hash, must_change=EXCLUDED.must_change", (username, hash_password(password), must_change)),
            ("DELETE FROM admin_session WHERE username=%s", (username,)))

    async def open_session(self, username: str) -> str:
        session = secrets.token_urlsafe(32)
        await self._q(
            ("DELETE FROM admin_session WHERE expires_at <= now()", ()),
            ("INSERT INTO admin_session (session_hash, username, expires_at) VALUES (%s, %s, %s)",
             (_hash(session), username, _now() + _dt.timedelta(hours=SESSION_HOURS))))
        return session

    async def session_admin(self, session: str) -> Admin | None:
        row = await self._q(
            ("SELECT a.username, a.pw_hash, a.must_change FROM admin_session s JOIN admin_user a ON a.username = s.username "
             "WHERE s.session_hash=%s AND s.expires_at > now()", (_hash(session),)))
        return Admin(*row) if row else None

    async def close_session(self, session: str) -> None:
        await self._q(("DELETE FROM admin_session WHERE session_hash=%s", (_hash(session),)))


def main(argv: list[str]) -> int:
    from copilot.config import load_config

    if len(argv) != 2 or argv[0] != "set" or not USERNAME_RE.match(normalize_username(argv[1])):
        print("usage: python -m copilot.admin_users set <username>   (3-64 characters: a-z 0-9 . _ @ + -)", file=sys.stderr)
        return 2
    dsn = load_config().database_url
    if not dsn:
        print("DATABASE_URL is not set: admins are stored in Postgres", file=sys.stderr)
        return 1
    db.ensure_schema(dsn)
    username = normalize_username(argv[1])
    password = generate_password(username)
    asyncio.run(PgAdminStore(dsn).set_password(username, password, must_change=True))
    print(password)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
