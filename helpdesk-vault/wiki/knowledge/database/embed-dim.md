---
type: knowledge
tags: [postgres, pgvector, embeddings]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py"]
---

# `EMBED_DIM` — the pinned dimension

`EMBED_DIM = 384` (`db.py:20`) and the `vector(384)` column must match the active `EMBED_MODEL`
(default `BAAI/bge-small-en-v1.5`, 384 dims).

Switching to a model with a different dimension is a **migration of both** the constant and the
schema (and a re-embed of the corpus) — the column type is not auto-derived. See
[[wiki/knowledge/rag-pipeline]].

Back to [[wiki/knowledge/database]].
