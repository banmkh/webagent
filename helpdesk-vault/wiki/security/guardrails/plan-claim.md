---
type: security
tags: [plan-store, single-use, atomic-claim, invariants]
updated: 2026-07-16
status: current
sources: ["src/copilot/store.py"]
---

# Atomic single-use plan claim

A staged plan must be executable **exactly once**. The `PlanStore` Protocol (`src/copilot/store.py:29`) defines `create_plan`, `get_plan(plan_id, session_ref)` (an ownership check), and `claim_plan(plan_id, session_ref)` (the atomic single-use gate).

Two errors distinguish the failure modes (`src/copilot/store.py:21`): `PlanNotFound`, and `PlanConflict` ("no longer pending: executed, expired, or wrong session").

`_row_to_plan` (`src/copilot/store.py:120`) projects the Postgres `claimed` boolean into the same `status` string the in-memory store uses, so both implementations return an **identical** plan shape to callers. The app picks `PgPlanStore` when `DATABASE_URL` is set, else `InMemoryPlanStore` ([[wiki/architecture/http-api]], [[wiki/knowledge/database]]).

The two implementations: [[wiki/security/guardrails/plan-store-impls]].

Hub: [[wiki/security/guardrails]]
