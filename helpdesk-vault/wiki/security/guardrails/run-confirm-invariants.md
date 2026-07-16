---
type: security
tags: [run-confirm, invariants, verification, single-use, non-downgrade]
updated: 2026-07-16
status: current
sources: ["src/copilot/graph.py"]
---

# run_confirm's five documented invariants

`run_confirm` (`src/copilot/graph.py:202`, docstring `graph.py:214-221`) is the standalone, non-graph entry for executing a confirmed plan. Ordered steps:

1. **Ownership check** — `get_plan(plan_id, session_ref)`; `PlanNotFound` → `refused`/`plan_not_found`.
2. **Action lookup** — `get_action(name)`; `None` → `refused`/`unknown_action`.
3. **L3 verify before claim** — if L3 and **not** `dev_mode`, hard-refuse `blocked`/`verification_unavailable`. In `dev_mode`, build a `DevStubVerifier` and `enforce_verification`; a `VerificationError` → `blocked`/`verification_failed` **without claiming** (retryable).
4. **Atomic single-use claim** — `claim_plan`; `PlanNotFound`→`plan_not_found`, `PlanConflict`→`plan_not_pending`.
5. **Re-derive and dispatch** — build `ActionBuildCtx(session_ref, user_ref)`; `action.build` (`ActionError`→`refused`/`action_build_error`); `get_adapter("api").execute` (exception→`refused`/`execution_failed`); wrap `StepResult` into `AgentResult(EXECUTED)`.

Also invariant: **level non-downgrade** — sensitivity read from the registry, never a stored int.

Hub: [[wiki/security/guardrails]]
