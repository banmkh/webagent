---
type: architecture
tags: [critic-loop, bounded, manager, eval-attempts]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/manager.py", "src/copilot/graph.py"]
---

# The bounded critic cycle

The `generate → evaluate → manager → generate` loop is compiled **unconditionally** into the one
process-wide graph. What keeps it from running forever is **not** LangGraph's `recursion_limit` —
it is the manager node. On each pass the manager compares the clamped verdict against `EVAL_MIN`;
if the answer is below bar and `eval_attempts < EVAL_MAX_ATTEMPTS`, it emits `regenerate` **and
increments `eval_attempts` itself** (never recomputing the counter from critic output). Once
attempts are exhausted the manager emits `abstain` instead.

Because the counter is monotonic and manager-owned, the number of regenerations is provably
bounded by `EVAL_MAX_ATTEMPTS` (clamped to `[0, 3]`). Full mechanics:
[[wiki/concepts/abstain-and-critic]].

← Back to [[wiki/architecture/agent-graph]]
