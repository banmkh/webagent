"""PlanStore Protocol + InMemoryPlanStore + PgPlanStore, both atomic single-use.

The Protocol is the contract: `app.lifespan` picks InMemoryPlanStore (dev/tests,
`DATABASE_URL` unset) or PgPlanStore (Postgres) without any change to call sites in
`graph.run_confirm`. PgPlanStore makes the single-use claim atomic in SQL via a
conditional `UPDATE ... WHERE claimed=false AND expires_at>now() RETURNING`, so it
holds across workers/replicas — unlike the single-process InMemoryPlanStore.
"""

import asyncio
import datetime
import logging
import uuid
from typing import Any, Protocol

from copilot import db

logger = logging.getLogger(__name__)


class PlanNotFound(Exception):
    pass


class PlanConflict(Exception):
    """Plan is no longer pending (already executed, expired, or wrong session)."""


class PlanStore(Protocol):
    async def create_plan(
        self,
        action_name: str,
        action_args: dict[str, Any],
        sensitivity_level: int,
        session_ref: str,
        correlation_id: str,
        ttl_seconds: int,
    ) -> str:
        """Persist a new pending plan. Returns the generated plan ID."""
        ...

    async def get_plan(self, plan_id: str, session_ref: str) -> dict[str, Any]:
        """Return plan dict or raise PlanNotFound."""
        ...

    async def claim_plan(self, plan_id: str, session_ref: str) -> dict[str, Any]:
        """Atomic single-use claim. Returns plan dict or raises PlanConflict."""
        ...

    async def record_verify_failure(self, plan_id: str, session_ref: str) -> int:
        """Count one wrong L3 challenge code; returns the new attempt total."""
        ...


class InMemoryPlanStore:
    """In-memory PlanStore for dev / tests.

    WARNING: Single-process only. Multiple uvicorn workers or replicas will each
    hold their own in-memory store, breaking the single-use plan-claim guarantee
    (a plan confirmed on one worker is still pending on the others). Use a
    database-backed PlanStore for any multi-worker or multi-replica deployment.

    Thread-safety via asyncio.Lock (single event-loop only).
    """

    def __init__(self) -> None:
        logger.warning(
            "InMemoryPlanStore is single-process/dev-only. "
            "Multiple workers or replicas will break the single-use plan guarantee. "
            "Replace with a DB-backed PlanStore for production."
        )
        self._plans: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def create_plan(
        self,
        action_name: str,
        action_args: dict[str, Any],
        sensitivity_level: int,
        session_ref: str,
        correlation_id: str,
        ttl_seconds: int,
        verify_hash: str = "",
        tool_spec: dict[str, Any] | None = None,
    ) -> str:
        plan_id = str(uuid.uuid4())
        expires_at = datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(
            seconds=ttl_seconds
        )
        async with self._lock:
            self._plans[plan_id] = {
                "id": plan_id,
                "action_name": action_name,
                "action_args": dict(action_args),
                "sensitivity_level": sensitivity_level,
                "session_ref": session_ref,
                "correlation_id": correlation_id,
                "expires_at": expires_at,
                "status": "pending",
                "verify_hash": verify_hash,
                "verify_attempts": 0,
                "tool_spec": dict(tool_spec) if tool_spec else None,
            }
        return plan_id

    async def get_plan(self, plan_id: str, session_ref: str) -> dict[str, Any]:
        async with self._lock:
            plan = self._plans.get(plan_id)
            # Ownership check inside the lock to prevent TOCTOU on concurrent gets.
            if plan is None or plan["session_ref"] != session_ref:
                raise PlanNotFound(plan_id)
            return dict(plan)

    async def claim_plan(self, plan_id: str, session_ref: str) -> dict[str, Any]:
        async with self._lock:
            plan = self._plans.get(plan_id)
            if plan is None or plan["session_ref"] != session_ref:
                raise PlanNotFound(plan_id)
            now = datetime.datetime.now(tz=datetime.timezone.utc)
            expires = plan["expires_at"]
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=datetime.timezone.utc)
            if plan["status"] != "pending" or expires <= now:
                raise PlanConflict(plan_id)
            plan["status"] = "executed"
            return dict(plan)


    async def record_verify_failure(self, plan_id: str, session_ref: str) -> int:
        async with self._lock:
            plan = self._plans.get(plan_id)
            if plan is None or plan["session_ref"] != session_ref:
                raise PlanNotFound(plan_id)
            plan["verify_attempts"] = int(plan.get("verify_attempts", 0)) + 1
            return plan["verify_attempts"]


def _row_to_plan(row: dict[str, Any]) -> dict[str, Any]:
    """Map a DB `plan` row to the dict shape callers expect from InMemoryPlanStore.

    `claimed` (bool) is projected to the `status` string ("executed"/"pending") so
    the returned shape is identical across both stores.
    """
    return {
        "id": str(row["id"]),
        "action_name": row["action_name"],
        "action_args": row["action_args"] or {},
        "sensitivity_level": row["sensitivity"],
        "session_ref": row["session_ref"],
        "correlation_id": row["correlation_id"],
        "expires_at": row["expires_at"],
        "status": "executed" if row["claimed"] else "pending",
        "verify_hash": row.get("verify_hash") or "",
        "verify_attempts": int(row.get("verify_attempts") or 0),
        "tool_spec": row.get("tool_spec") or None,
    }


def _is_uuid(value: str) -> bool:
    """Guard for the uuid-typed `plan.id` column: a caller-supplied id that isn't a
    UUID can never match a row, and passing it through would make psycopg raise
    (InvalidTextRepresentation) — surfacing as a 500 instead of `plan_not_found`."""
    try:
        uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


class PgPlanStore:
    """Postgres-backed PlanStore. Survives restarts; claim is atomic across workers.

    Uses short-lived async psycopg connections (no pool) — adequate for the
    single-worker dev deployment and keeps lifespan free of pool management.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    async def create_plan(
        self,
        action_name: str,
        action_args: dict[str, Any],
        sensitivity_level: int,
        session_ref: str,
        correlation_id: str,
        ttl_seconds: int,
        verify_hash: str = "",
        tool_spec: dict[str, Any] | None = None,
    ) -> str:
        from psycopg.types.json import Json  # lazy: only when Pg store is used

        plan_id = str(uuid.uuid4())
        expires_at = datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(
            seconds=ttl_seconds
        )
        conn = await db.connect_async(self._dsn)
        async with conn:
            await conn.execute(
                "INSERT INTO plan (id, action_name, action_args, sensitivity, "
                "session_ref, correlation_id, expires_at, claimed, verify_hash, tool_spec) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, false, %s, %s)",
                (
                    plan_id,
                    action_name,
                    Json(dict(action_args)),
                    sensitivity_level,
                    session_ref,
                    correlation_id,
                    expires_at,
                    verify_hash,
                    Json(dict(tool_spec)) if tool_spec else None,
                ),
            )
        return plan_id

    async def get_plan(self, plan_id: str, session_ref: str) -> dict[str, Any]:
        if not _is_uuid(plan_id):
            raise PlanNotFound(plan_id)
        row = await self._fetch(plan_id, session_ref)
        if row is None:
            raise PlanNotFound(plan_id)
        return _row_to_plan(row)

    async def claim_plan(self, plan_id: str, session_ref: str) -> dict[str, Any]:
        if not _is_uuid(plan_id):
            raise PlanNotFound(plan_id)
        # Atomic single-use claim: the conditional UPDATE either flips claimed on a
        # still-pending, unexpired, owned row (RETURNING it) or affects nothing.
        # Two concurrent claims serialize on the row lock — exactly one wins.
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE plan SET claimed=true "
                    "WHERE id=%s AND session_ref=%s AND claimed=false AND expires_at>now() "
                    "RETURNING id, action_name, action_args, sensitivity, session_ref, "
                    "correlation_id, expires_at, claimed, verify_hash, verify_attempts, tool_spec",
                    (plan_id, session_ref),
                )
                row = await cur.fetchone()
                if row is not None:
                    return _row_to_plan(dict(zip([c.name for c in cur.description], row)))
            # UPDATE claimed nothing: distinguish not-found from conflict.
            not_found = await self._fetch(plan_id, session_ref, conn=conn) is None
        if not_found:
            raise PlanNotFound(plan_id)
        raise PlanConflict(plan_id)

    async def record_verify_failure(self, plan_id: str, session_ref: str) -> int:
        if not _is_uuid(plan_id):
            raise PlanNotFound(plan_id)
        conn = await db.connect_async(self._dsn)
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE plan SET verify_attempts = verify_attempts + 1 "
                    "WHERE id=%s AND session_ref=%s RETURNING verify_attempts",
                    (plan_id, session_ref),
                )
                row = await cur.fetchone()
        if row is None:
            raise PlanNotFound(plan_id)
        return int(row[0])

    async def _fetch(
        self, plan_id: str, session_ref: str, conn: Any = None
    ) -> dict[str, Any] | None:
        own_conn = conn is None
        if own_conn:
            conn = await db.connect_async(self._dsn)
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT id, action_name, action_args, sensitivity, session_ref, "
                    "correlation_id, expires_at, claimed, verify_hash, verify_attempts, tool_spec "
                    "FROM plan WHERE id=%s AND session_ref=%s",
                    (plan_id, session_ref),
                )
                row = await cur.fetchone()
                if row is None:
                    return None
                return dict(zip([c.name for c in cur.description], row))
        finally:
            if own_conn:
                await conn.close()
