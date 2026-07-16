---
type: llm
tags: [failure-modes, critic]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/evaluate.py"]
---

# (e) The Critic-Truncation Bug (fixed)

The critic call once had a hardcoded `max_tokens=120`. Verbose verdict JSON was
truncated mid-string, so parsing failed and the manager **constantly failed
open** — the critic was effectively disabled without any error.

Fixed **2026-07-08 (commit `bbefb1a`)** by un-pinning `max_tokens`.

**Lesson:** a too-small output cap on a JSON-producing call is a silent
correctness bug, not just a truncated string.

Part of [[wiki/llm/failure-modes]].
