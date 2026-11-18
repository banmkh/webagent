---
type: knowledge
tags: [rag, embeddings, fastembed]
updated: 2026-11-18
status: current
sources: ["src/copilot/knowledge/embedder.py", "src/copilot/db.py"]
---

# Embedding — fastembed, lazy, behind a Protocol

`Embedder` (`embedder.py:12`) is a one-method Protocol: `embed(texts) -> list[list[float]]`. The
production implementation `FastEmbedEmbedder` (`embedder.py:17`) wraps `fastembed` with the
default model `BAAI/bge-small-en-v1.5` (`EMBED_MODEL`), producing **384-dimensional** vectors.

The `fastembed` import happens **lazily in the constructor**, not at module scope — there is no
module-level `import fastembed`. A missing dependency raises a `RuntimeError` pointing at the
`copilot[embeddings]` extra rather than an opaque `ImportError`. This keeps the base package and
the offline test suite (which injects a fake `Embedder`) free of the ML runtime.

The 384 dimension is pinned in two places that must move together: `EMBED_DIM = 384` (`db.py:20`)
and `vector(384)` in the schema. Changing to a different-dimension model requires migrating both
— see [[wiki/knowledge/database]].

**2026-11-18:** queries and passages are now embedded with per-model role prefixes (`embed_query` /
`embed_passages`, `MODEL_PREFIXES`), and `intfloat/multilingual-e5-small` (384-d) is registered from
its ONNX export for non-English sites — see [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]].

Back to [[wiki/knowledge/rag-pipeline]].
