---
type: knowledge
tags: [rag, retrieval, config]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/index.py"]
---

# The `KnowledgeIndex` singleton switch

`KnowledgeIndex` (`index.py:21`) is the Protocol both backends satisfy:
`.retrieve(query) -> list[(Chunk, float)]`. `init_knowledge_index` (`index.py:31`) is called
**once** at app lifespan startup and **branches on `DATABASE_URL`**:

- `DATABASE_URL` set → `PgKnowledgeIndex`.
- Empty → `load_corpus` → `KnowledgeStore.build` → `Retriever` (in-memory).

It accepts an injected `Embedder` or constructs a `FastEmbedEmbedder`. `get_knowledge_index`
(`index.py:55`) is the accessor and raises `RuntimeError` if called before init; `reset`
(`index.py:62`) is a test helper.

This is the **same `DATABASE_URL` switch** that selects the plan store backend — see
[[wiki/knowledge/database]].

Back to [[wiki/knowledge/rag-pipeline]].
