---
type: knowledge
tags: [postgres, pgvector, schema, hnsw, migrations, plan-store]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py", "db/schema.sql"]
---

# Database — Postgres + pgvector schema

**TL;DR:** One pgvector-enabled Postgres database backs the knowledge index, the crawler, and the
single-use action-plan store. Five tables — `site`, `document`, `chunk`, `plan`, `crawl_run` —
defined once in `SCHEMA_SQL` (`db.py:22`) and applied two idempotent ways (compose init mount +
`ensure_schema()`). All optional: `psycopg` is a lazily-imported extra, and with `DATABASE_URL`
empty the system falls back to in-memory stores. Embedding dimension is pinned at **384**.

## Pages

- [[wiki/knowledge/database/site-scoped-retrieval]] — KB_SITE_DOMAIN pins retrieval to one site (2026-07-16 incident).
- [[wiki/knowledge/database/store-switch]] — `DATABASE_URL`: in-memory vs Postgres
- [[wiki/knowledge/database/schema-corpus]] — `site` / `document` / `chunk` tables
- [[wiki/knowledge/database/hnsw-index]] — why HNSW over ivfflat for the vector index
- [[wiki/knowledge/database/schema-plan-crawlrun]] — `plan` claim row + live `crawl_run`
- [[wiki/knowledge/database/embed-dim]] — the `EMBED_DIM = 384` pin
- [[wiki/knowledge/database/vector-as-text]] — no pgvector adapter; `format_vector`
- [[wiki/knowledge/database/schema-apply-connect]] — apply paths + the lazy `psycopg`

## See also

- [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/crawler]] · [[wiki/security/guardrails]] · [[wiki/ops/docker-and-ci]] · [[wiki/ops/configuration]] · [[overview]]
