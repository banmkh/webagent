---
type: knowledge
tags: [rag, retrieval, embeddings, chunking, pgvector, abstain]
updated: 2026-11-18
status: current
sources: ["src/copilot/knowledge/chunker.py", "src/copilot/knowledge/embedder.py", "src/copilot/knowledge/store.py", "src/copilot/knowledge/retriever.py", "src/copilot/knowledge/pg_index.py", "src/copilot/knowledge/index.py", "src/copilot/knowledge/loader.py", "src/copilot/knowledge/__init__.py"]
---

# RAG Pipeline — chunk, embed, store, retrieve

**TL;DR:** Under `src/copilot/knowledge/`, markdown becomes deterministic per-heading chunks,
embedded once with local `bge-small-en-v1.5` (384 dims) and served as cosine top-K through one
`KnowledgeIndex` Protocol — in-memory numpy for dev/tests, `PgKnowledgeIndex`/pgvector for real
deployments. A `KB_MIN_SCORE` floor makes the agent
[[wiki/concepts/abstain-and-critic|abstain]] in code, before any LLM call. Feeds the `retrieve` /
`generate` nodes of [[wiki/architecture/agent-graph]].

## Pages

- [[wiki/knowledge/rag-pipeline/chunking]] — one chunk per `##` section, deterministic ids
- [[wiki/knowledge/rag-pipeline/chunk-splitting]] — `_split_body` greedy pack + tail merge
- [[wiki/knowledge/rag-pipeline/chunk-wrap-oversized]] — `_wrap_oversized` hard slice
- [[wiki/knowledge/rag-pipeline/chunk-dataclass]] — `url` vs relative `source`
- [[wiki/knowledge/rag-pipeline/embedding]] — fastembed, lazy import, 384 dims
- [[wiki/knowledge/rag-pipeline/retrieval-in-memory]] — `KnowledgeStore` + `Retriever`
- [[wiki/knowledge/rag-pipeline/retrieval-postgres]] — `PgKnowledgeIndex`, document JOIN
- [[wiki/knowledge/rag-pipeline/index-switch]] — the `DATABASE_URL` branch
- [[wiki/knowledge/rag-pipeline/corpus-loading]] — glob + symlink guard
- [[wiki/knowledge/rag-pipeline/abstention]] — the empty-corpus answered-abstain
- [[wiki/knowledge/rag-pipeline/env-config]] — `KB_*` / `EMBED_*` knobs
- [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]] — **2026-11-18:** page-aware chunks, role prefixes, multilingual-e5-small, diacritic-aware BM25 routing (Hit@4 0.496 → 0.922 on Vietnamese)

## See also

- [[wiki/knowledge/crawler]] · [[wiki/knowledge/database]] · [[wiki/architecture/agent-graph]] · [[wiki/ops/configuration]] · [[overview]]
