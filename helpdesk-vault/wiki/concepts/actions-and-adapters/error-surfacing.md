---
type: concept
tags: [actions, errors, fastapi, result]
updated: 2026-07-16
status: current
sources: ["src/copilot/result.py"]
---

# Failed-step error surfacing

When an executed call comes back `ok: false`, both execute paths (the L1 `execute_node` and the L2/L3 `run_confirm`) populate `StepResult.error` via `error_summary(body)` (`src/copilot/result.py`): it extracts FastAPI's `detail` (string, or the first three `{loc, msg}` validation entries as `field: msg`), falls back to `error`/`message` keys or a raw string body, and caps at 200 chars.

The widget already rendered `step.error` when present — before this, a 422 whose Pydantic reason sat in the response body displayed as a bare `update_profile failed (422)` (found in the 2026-07-16 steam-clone all-API test). The structured `result` (raw body) is unchanged; the summary is additive and never re-enters classify/plan.

↩ Hub: [[wiki/concepts/actions-and-adapters]]
