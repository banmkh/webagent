---
type: security
tags: [plan-store, postgres, in-memory, single-use, toctou]
updated: 2026-07-16
status: current
sources: ["src/copilot/store.py"]
---

# Plan store — the two implementations

- **`PgPlanStore`** (`src/copilot/store.py:138`) survives restarts and is atomic across workers. Its `claim_plan` (`src/copilot/store.py:187`) issues a single conditional UPDATE: `UPDATE plan SET claimed = true WHERE id = %s AND session_ref = %s AND claimed = false AND expires_at > now() RETURNING …`. Concurrent claims serialize on the row lock and exactly one wins; if nothing was updated, a follow-up `_fetch` distinguishes `PlanNotFound` from `PlanConflict`.
- **`InMemoryPlanStore`** (`src/copilot/store.py:51`) is **single-process only** — multi-worker deployment would break single-use. It guards state with an `asyncio.Lock`, does its ownership check inside the lock (closing the TOCTOU window), and on claim verifies the plan is pending and not expired (tz-normalizing naive datetimes) before flipping it to "executed", else raises `PlanConflict`.

Concept + protocol: [[wiki/security/guardrails/plan-claim]].

Hub: [[wiki/security/guardrails]]
