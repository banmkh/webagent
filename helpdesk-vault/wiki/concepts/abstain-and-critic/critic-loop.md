---
type: concept
tags: [critic, bounded-loop, evaluate, manager]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/evaluate.py", "src/copilot/nodes/manager.py"]
---

# The critic loop

For answers that are neither strong-score-skipped nor already abstained, a two-node critic loop scores the draft and decides its fate. The loop is `generate → evaluate → manager → generate`, and it is **bounded by the manager**, not by any recursion limit — see [[wiki/architecture/agent-graph]].

The critic ([[wiki/concepts/abstain-and-critic/evaluate-critic]]) scores the draft and fails open; the manager ([[wiki/concepts/abstain-and-critic/manager-node]]) is deterministic and decides send / regenerate / abstain, owning the attempt counter that makes the loop provably terminate.

↩ Hub: [[wiki/concepts/abstain-and-critic]]
