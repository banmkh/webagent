---
type: ops
tags: [ops, configuration, environment]
updated: 2026-07-16
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# Knowledge & RAG Config

| Variable | Default | Purpose |
|----------|---------|---------|
| `KNOWLEDGE_DIR` | `helpdesk-vault/knowledge` | Static corpus directory, scanned at startup (`*.md` / `*.txt`). |
| `KB_TOP_K` | `4` | Number of chunks retrieved per query. |
| `KB_MIN_SCORE` | `0.3` | Minimum retrieval score; below this the agent abstains rather than answer. |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | fastembed ONNX model, baked into the image at build time. |
| `DATABASE_URL` | *(empty; compose sets it)* | When set → Postgres plan store + pgvector retrieval. Unset → in-memory store and retrieval. |

RAG flow: [[wiki/knowledge/rag-pipeline]]; persistence: [[wiki/knowledge/database]]; abstain threshold: [[wiki/concepts/abstain-and-critic]].

Part of [[wiki/ops/configuration]].
