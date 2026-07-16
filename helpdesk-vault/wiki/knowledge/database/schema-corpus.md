---
type: knowledge
tags: [postgres, pgvector, schema, hnsw]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py", "db/schema.sql"]
---

# Schema — `site` / `document` / `chunk`

Five tables are defined once in `SCHEMA_SQL` (`db.py:22`), kept in sync with `db/schema.sql`; it
opens with `CREATE EXTENSION IF NOT EXISTS vector;`.

**`site`** — `id UUID PK`, `domain TEXT UNIQUE NOT NULL`, `created_at`. One row per
crawled/ingested domain; `UNIQUE(domain)` is what `ensure_site`'s `ON CONFLICT (domain)` targets.

**`document`** — `id UUID PK`, `site_id UUID FK → site ON DELETE CASCADE`, `url TEXT NOT NULL`,
`title TEXT DEFAULT ''`, `content_hash TEXT NOT NULL`, `fetched_at`, **`UNIQUE(site_id, url)`** (the
upsert target). `content_hash` (SHA-256 of page text) drives upsert-by-hash. See [[wiki/knowledge/crawler]].

**`chunk`** — `id UUID PK`, `document_id UUID FK → document ON DELETE CASCADE`, `ord INT`, `text`,
`source`, `title`, `embedding vector(384) NOT NULL`. `ord` preserves in-document order; deleting a
document cascades its chunks (wholesale replacement relies on this). Its vector index is covered in
[[wiki/knowledge/database/hnsw-index]].

Back to [[wiki/knowledge/database]].
