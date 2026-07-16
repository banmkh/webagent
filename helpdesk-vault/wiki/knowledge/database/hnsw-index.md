---
type: knowledge
tags: [postgres, pgvector, hnsw]
updated: 2026-07-16
status: current
sources: ["db/schema.sql"]
---

# The vector index — HNSW over ivfflat

The `chunk` vector index `chunk_embedding_cos_idx` (`schema.sql:42`) is
`USING hnsw (embedding vector_cosine_ops)`.

HNSW is chosen over ivfflat deliberately: ivfflat needs a training set of existing rows to build its
lists and degrades on a small/empty table, whereas **HNSW needs no training set and gives good
recall regardless of row count** — so a freshly-crawled corpus of a few dozen chunks retrieves
correctly from the first insert.

No explicit `m` / `ef_construction` are set; pgvector defaults apply.

Back to [[wiki/knowledge/database]].
