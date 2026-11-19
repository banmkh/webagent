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
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | fastembed ONNX model, baked into the image at build time. The image also bakes `intfloat/multilingual-e5-small` (the Vietnamese setting). |
| `DATABASE_URL` | *(empty; compose sets it)* | When set → Postgres plan store (+ pgvector retrieval under `KB_BACKEND=auto`). Unset → in-memory store and retrieval. |
| `KB_BACKEND` | `auto` | `auto` = pgvector iff `DATABASE_URL`; `memory` = in-memory hybrid (page headers + routed BM25) from `KNOWLEDGE_DIR` even with a database, which is what the AWS deploy uses because the Pg path is dense-only; `pg` = pgvector (requires `DATABASE_URL`). |

RAG flow: [[wiki/knowledge/rag-pipeline]]; persistence: [[wiki/knowledge/database]]; abstain threshold: [[wiki/concepts/abstain-and-critic]].

Part of [[wiki/ops/configuration]].
