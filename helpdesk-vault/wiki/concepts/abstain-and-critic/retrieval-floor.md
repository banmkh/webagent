---
type: concept
tags: [abstain, retrieval, deterministic, rag]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/retrieve.py"]
---

# Layer 1 — the deterministic retrieval floor (before any LLM call)

`retrieve_node` (`src/copilot/nodes/retrieve.py:14`) is pure, deterministic top-K retrieval reading **only** `message`. If the knowledge index returns nothing, or nothing clears the `KB_MIN_SCORE` floor, the node abstains **in code, before any LLM call is made**: it sets `status = "answered"` and `answer = ABSTAIN_ANSWER`. This is the cheapest and most reliable guard — no model is ever asked to reason about context that does not exist. The `_after_retrieve` router ([[wiki/architecture/agent-graph]]) sees the already-set `answered` status and routes straight to `respond`, skipping generation entirely.

↩ Hub: [[wiki/concepts/abstain-and-critic]]
