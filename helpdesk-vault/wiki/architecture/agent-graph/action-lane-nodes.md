---
type: architecture
tags: [langgraph, nodes, plan, guard, execute, respond]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/plan.py", "src/copilot/nodes/guard.py", "src/copilot/nodes/execute.py", "src/copilot/nodes/respond.py"]
---

# Action-lane nodes

- **build_plan** (`plan_node`, `src/copilot/nodes/plan.py:13`) — synchronous; it **never**
  dispatches. Validates the classified action against the registry, looks up its
  server-authoritative sensitivity, and assembles the `plan` dict. Registered as `build_plan`
  (not `plan`) to avoid colliding with the `plan` state key (`graph.py:110`). See
  [[wiki/concepts/actions-and-adapters]].
- **guard** (`guard_node`, `src/copilot/nodes/guard.py:13`) — synchronous; maps plan sensitivity
  to a route via `guardrails.evaluate`: L1 → execute, L2 → needs_confirmation, L3 →
  needs_verification. See [[wiki/security/guardrails]].
- **execute** (`execute_node`, `src/copilot/nodes/execute.py:13`) — asynchronous; the **only**
  dispatching node, and only for L1 actions. It **re-derives** the `HTTPCall` from the stored
  `(action_name, action_args)` rather than trusting any stored method/path/body.
- **respond** (`respond_node`, `src/copilot/nodes/respond.py:34`) — synchronous; the single exit.
  Assembles the final `AgentResult` and writes `agent_result_dict`. It **never reads** the
  internal `eval*` keys.

← Back to [[wiki/architecture/agent-graph]]
