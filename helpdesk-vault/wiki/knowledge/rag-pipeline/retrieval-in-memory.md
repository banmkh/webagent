---
type: knowledge
tags: [rag, retrieval]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/store.py", "src/copilot/knowledge/retriever.py"]
---

# In-memory retrieval — `KnowledgeStore` + `Retriever`

`KnowledgeStore` (`store.py:13`) is the dev/test backend:

- `build` (`store.py:19`) embeds every chunk **once**, stacks the vectors into a matrix, and
  **L2-normalizes** each row (a zero-norm row is divided by 1.0 to avoid NaN). An empty corpus
  yields a `zeros((0,0))` matrix.
- `search` (`store.py:32`) normalizes the query vector, computes `scores = matrix @ query_vec`
  (cosine similarity, since both sides are unit-normalized), and returns the top-K by
  `argsort(-scores)[:k]`. An empty or zero-norm query returns `[]`.

`Retriever` (`retriever.py:7`) wraps a store and applies the score floor: `retrieve`
(`retriever.py:13`) keeps only results with `score >= min_score`.

Same `.retrieve` contract as the Postgres backend — see
[[wiki/knowledge/rag-pipeline/retrieval-postgres]].

Back to [[wiki/knowledge/rag-pipeline]].
