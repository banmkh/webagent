---
type: architecture
tags: [langgraph, routing, conditional-edges]
updated: 2026-07-16
status: current
sources: ["src/copilot/graph.py"]
---

# The five routing functions

Each conditional edge is a pure Python router that reads state and returns the next node name.

- **`_after_classify`** (`graph.py:60`): `action` → `build_plan`; `question` → `retrieve`; outlier
  → `respond`.
- **`_after_guard`** (`graph.py:89`): a terminal status (`needs_clarification`/`refused` set by
  `plan_node`) or `guard_decision is None` → `respond`; `route == "execute"` → `execute`; else →
  `respond` (confirmation / verification are surfaced by respond, not dispatched).
- **`_after_retrieve`** (`graph.py:68`): if `retrieve_node` already set `status == "answered"` (its
  in-code abstain) → `respond`; else → `generate`.
- **`_after_generate`** (`graph.py:75`): calls `load_config()` **at invoke time** so
  `EVAL_ENABLED`/`EVAL_STRONG_SCORE` apply without rebuilding the graph. Eval disabled → `respond`;
  else take the max `score` across `rag_results` — if `>= eval_strong_score` (strong retrieval,
  skip critic) → `respond`, else → `evaluate`.
- **`_after_manager`** (`graph.py:85`): `regenerate` → `generate`, else → `respond`.

← Back to [[wiki/architecture/agent-graph]]
