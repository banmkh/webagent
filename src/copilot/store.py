"""PlanStore Protocol + InMemoryPlanStore with atomic single-use claim.

Deferred seam: replace InMemoryPlanStore with an asyncpg-backed implementation
(asyncpg.Pool, atomic UPDATE … SET status='executed' WHERE … AND status='pending')
without changing call sites — the Protocol is the contract.
"""

import asyncio
import datetime
import logging
import uuid
from typing import Any, Protocol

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
