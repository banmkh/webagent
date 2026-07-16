---
type: knowledge
tags: [rag, config]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/__init__.py"]
---

# RAG env knobs

Relevant env knobs (full list in [[wiki/ops/configuration]]):

| Env | Default | Meaning |
|-----|---------|---------|
| `KNOWLEDGE_DIR` | `helpdesk-vault/knowledge` | Local corpus root (in-memory backend) |
| `KB_TOP_K` | `4` | Chunks returned per query |
| `KB_MIN_SCORE` | `0.3` | Cosine floor; below-floor results dropped → abstain |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | fastembed model (384 dims) |
| `KB_SOURCE_BASE_URL` | `""` | Prefix for building citation URLs from local sources |
| `DATABASE_URL` | `""` | Empty → in-memory; set → `PgKnowledgeIndex` |

Back to [[wiki/knowledge/rag-pipeline]].
