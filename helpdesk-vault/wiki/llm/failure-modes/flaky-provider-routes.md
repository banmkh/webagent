---
type: llm
tags: [openrouter, free-tier, failure-modes, retries]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py"]
---

# (c) Flaky Free Provider Routes

Free provider routes are intermittently broken. Observed at worst **~1 in 5 turns
degraded**:

- intermittent **429s**;
- **malformed bodies with `choices=None`** — which would `TypeError` on indexing
  before the `MalformedCompletionError` guard added in `llm.py`;
- **reasoning-wrapped or empty content** that breaks strict-JSON parsing in
  classify/evaluate.

Defenses in [[wiki/llm/failure-modes/defenses-shipped]] and
[[wiki/llm/failure-modes/defenses-queued]].

Part of [[wiki/llm/failure-modes]].
