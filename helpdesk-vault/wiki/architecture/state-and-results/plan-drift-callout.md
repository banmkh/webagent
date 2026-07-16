---
type: architecture
tags: [doc-drift, plan, httpcall, state]
updated: 2026-07-16
status: current
sources: ["src/copilot/state.py", "src/copilot/nodes/plan.py"]
---

# ⚠️ Plan field doc/code drift

> ⚠️ Doc/code drift — `state.py`. The comment above the `plan` field still reads
> "Contains: action_name, action_args, sensitivity, method, path, body, consequences, adapter".
> The actual `plan_node` (`src/copilot/nodes/plan.py`) **no longer stores** `method` / `path` /
> `body`: it deliberately discards the built `HTTPCall` because "storing method/path/body creates
> a stale second source of truth", and the call is re-derived at dispatch. The real plan dict is
> `{action_name, action_args, sensitivity, adapter, consequences}`. Trust the code, not the
> comment.

See [[wiki/security/guardrails]] on HTTPCall re-derivation.

← Back to [[wiki/architecture/state-and-results]]
