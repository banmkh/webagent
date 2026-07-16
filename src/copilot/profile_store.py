"""Versioned site-profile store (F1 Phase 4).

A profile is DRAFTED (e.g. LLM-generated from the site's description/docs) and only takes effect
once a human ACTIVATES it — at most one active version at a time. The active profile is warmed
into the site_profile() singleton at startup and on activation (see set_db_active_profile).

Mirrors store.py: a Protocol with an in-memory dev/test impl and a Postgres impl using
short-lived async psycopg connections. Single-tenant, single-worker assumption (the in-memory
store is per-process; the Pg store's active row is authoritative across restarts).
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import uuid
from typing import Any, Protocol

from copilot import db
from copilot.site_profile import SiteProfile, parse_profile, profile_to_dict

logger = logging.getLogger(__name__)


class ProfileNotFound(Exception):
    """Raised when activating/reading a version that does not exist."""


class SiteProfileStore(Protocol):
    async def save_draft(self, profile: SiteProfile, source: str = "drafted") -> int: ...
    async def list_versions(self) -> list[dict[str, Any]]: ...
    async def get(self, version: int) -> SiteProfile | None: ...
    async def activate(self, version: int) -> None: ...
    async def get_active(self) -> SiteProfile | None: ...


def _summary(version: int, status: str, source: str, profile_dict: dict, created_at: Any) -> dict[str, Any]:
    """A listing row — metadata + identity only, never the full framing body in a list view."""
    return {
        "version": version,
        "status": status,
        "source": source,
        "name": profile_dict.get("name", ""),
        "domain": profile_dict.get("domain", ""),
        "created_at": created_at,
    }


class InMemorySiteProfileStore:
    """In-memory store for dev / tests. Single-process; drafts are lost on restart."""

    def __init__(self) -> None:
        self._rows: dict[int, dict[str, Any]] = {}
        self._next = 1
        self._lock = asyncio.Lock()

    async def save_draft(self, profile: SiteProfile, source: str = "drafted") -> int:
        async with self._lock:
            version = self._next
            self._next += 1
            self._rows[version] = {
                "version": version,
                "status": "draft",
                "source": source,
                "profile": profile_to_dict(profile),
                "created_at": datetime.datetime.now(tz=datetime.timezone.utc),
            }
            return version

    async def list_versions(self) -> list[dict[str, Any]]:
        async with self._lock:
            rows = sorted(self._rows.values(), key=lambda r: r["version"], reverse=True)
            return [_summary(r["version"], r["status"], r["source"], r["profile"], r["created_at"]) for r in rows]

    async def get(self, version: int) -> SiteProfile | None:
        async with self._lock:
            row = self._rows.get(version)
            return parse_profile(row["profile"]) if row else None

    async def activate(self, version: int) -> None:
        async with self._lock:
            if version not in self._rows:
                raise ProfileNotFound(str(version))
            for r in self._rows.values():
                if r["status"] == "active":
                    r["status"] = "draft"
            self._rows[version]["status"] = "active"

    async def get_active(self) -> SiteProfile | None:
        async with self._lock:
            for r in self._rows.values():
                if r["status"] == "active":
                    return parse_profile(r["profile"])
            return None


class PgSiteProfileStore:
    """Postgres-backed store: survives restarts, at-most-one-active enforced by a partial index."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    async def save_draft(self, profile: SiteProfile, source: str = "drafted") -> int:
        from psycopg.types.json import Json  # lazy: only when the Pg store is used

        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM site_profile")
                (version,) = await cur.fetchone()
                await cur.execute(
                    "INSERT INTO site_profile (id, version, status, source, profile) "
                    "VALUES (%s, %s, 'draft', %s, %s)",
                    (str(uuid.uuid4()), version, source, Json(profile_to_dict(profile))),
                )
        return version

    async def list_versions(self) -> list[dict[str, Any]]:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT version, status, source, profile, created_at "
                    "FROM site_profile ORDER BY version DESC"
                )
                rows = await cur.fetchall()
        return [_summary(v, s, src, prof, created) for (v, s, src, prof, created) in rows]

    async def get(self, version: int) -> SiteProfile | None:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT profile FROM site_profile WHERE version=%s", (version,))
                row = await cur.fetchone()
        return parse_profile(row[0]) if row else None

    async def activate(self, version: int) -> None:
        conn = await db.connect_async(self._dsn)
        async with conn:  # one transaction: deactivate the old active first (partial unique index)
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE site_profile SET status='draft', activated_at=NULL WHERE status='active'"
                )
                await cur.execute(
                    "UPDATE site_profile SET status='active', activated_at=now() "
                    "WHERE version=%s RETURNING version",
                    (version,),
                )
                if await cur.fetchone() is None:
                    raise ProfileNotFound(str(version))

    async def get_active(self) -> SiteProfile | None:
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT profile FROM site_profile WHERE status='active' LIMIT 1")
                row = await cur.fetchone()
        return parse_profile(row[0]) if row else None
