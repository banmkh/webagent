---
type: security
tags: [http-call, plan-store, invariants, re-derivation]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/plan.py", "src/copilot/nodes/execute.py", "src/copilot/graph.py"]
---

# The HTTPCall is always re-derived at dispatch

`plan_node` builds the `HTTPCall` to validate the args, then **deliberately discards** it, because storing method/path/body creates a stale second source of truth (`src/copilot/nodes/plan.py`). The stored plan holds only `{action_name, action_args, sensitivity, adapter, consequences}` — see the doc-drift note in [[wiki/architecture/state-and-results]].

Both dispatch sites rebuild the call from the stored `(action_name, action_args)` via `get_action(...).build`:

- `execute_node` (`src/copilot/nodes/execute.py:13`) — the L1 in-graph path.
- `run_confirm` (`src/copilot/graph.py:202`) — the confirmed L2/L3 path.

So even if a stored plan were tampered with, the actual HTTP request is always regenerated from the registry's `build` function, never from stored request fields.

Hub: [[wiki/security/guardrails]]
