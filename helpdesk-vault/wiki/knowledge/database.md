---
type: knowledge
tags: [postgres, pgvector, schema, hnsw, migrations, plan-store]
updated: 2026-07-09
status: current
sources: ["src/copilot/db.py", "db/schema.sql"]
---

# Database — Postgres + pgvector schema

**TL;DR:** One pgvector-enabled Postgres database backs the knowledge index, the crawler, and
the single-use action-plan store. Five tables — `site`, `document`, `chunk`, `plan`,
`crawl_run` — are defined once in `SCHEMA_SQL` (`src/copilot/db.py:22`) and applied two
idempotent ways (compose init mount + `ensure_schema()`). Everything is optional: `psycopg` is
a lazily-imported extra, and with `DATABASE_URL` empty the whole system falls back to in-memory
stores. Embedding dimension is pinned at **384** in both `db.py` and the schema.

## The store switch

`DATABASE_URL` is the single switch. Empty → in-memory backends (numpy `KnowledgeStore` for
retrieval, an in-process dict for the plan store). Set → Postgres backends (`PgKnowledgeIndex`,
`PgCrawlSink`, and the Postgres plan store). The same env var flips retrieval and the plan
store together — see [[wiki/knowledge/rag-pipeline]] and [[wiki/security/guardrails]].

## Schema (`db/schema.sql` / `SCHEMA_SQL`)

The SQL is kept in sync between `db/schema.sql` and the `SCHEMA_SQL` string constant in
`src/copilot/db.py:22`. It opens with `CREATE EXTENSION IF NOT EXISTS vector;`.

### `site`
`id UUID PK`, `domain TEXT UNIQUE NOT NULL`, `created_at`. One row per crawled/ingested domain;
the `UNIQUE(domain)` is what `ensure_site`'s `ON CONFLICT (domain)` targets.

### `document`
`id UUID PK`, `site_id UUID FK → site ON DELETE CASCADE`, `url TEXT NOT NULL`,
`title TEXT DEFAULT ''`, `content_hash TEXT NOT NULL`, `fetched_at`, **`UNIQUE(site_id, url)`**.
The unique key is the upsert target; `content_hash` (SHA-256 of the page text) drives
upsert-by-hash so an unchanged page is skipped. See [[wiki/knowledge/crawler]].

### `chunk`
`id UUID PK`, `document_id UUID FK → document ON DELETE CASCADE`, `ord INT`, `text`, `source`,
`title`, `embedding vector(384) NOT NULL`. One row per retrievable chunk; `ord` preserves
in-document order. Deleting a document cascades its chunks (the crawler relies on this for
wholesale replacement).

**The vector index** `chunk_embedding_cos_idx` (`schema.sql:42`) is
`USING hnsw (embedding vector_cosine_ops)`. HNSW is chosen over ivfflat deliberately: ivfflat
needs a training set of existing rows to build its lists and degrades on a small/empty table,
whereas **HNSW needs no training set and gives good recall regardless of row count** — so a
freshly-crawled corpus of a few dozen chunks retrieves correctly from the first insert. No
explicit `m` / `ef_construction` are set; pgvector defaults apply.

### `plan`
`id UUID PK`, `action_name`, `action_args JSONB DEFAULT '{}'`, `sensitivity INT`,
`session_ref DEFAULT ''`, `correlation_id DEFAULT ''`, `expires_at`, **`claimed BOOLEAN DEFAULT
false`**, `created_at`. This is the **single-use claim row** behind the two-step confirm flow:
a stored plan is executed at most once via an atomic claim (`UPDATE ... SET claimed = true WHERE
id = … AND NOT claimed`) and expires at `expires_at`. Full semantics: [[wiki/security/guardrails]].

### `crawl_run`
`id`, `base_url`, `domain DEFAULT ''`, `kind DEFAULT 'crawl'` (`crawl | ingest`),
`status DEFAULT 'running'` (`running | done | failed`), the live counters `urls_discovered`,
`pages_fetched`, `pages_skipped`, `chunks_indexed`, `urls_filtered`, `error DEFAULT ''`,
`started_at`, `finished_at NULL`. It is **updated live during a run** so the
[[wiki/knowledge/crawler|/dashboard]] can watch counters climb. Index `crawl_run_started_idx` on
`(started_at DESC)` serves the dashboard's most-recent-first runs table.

Two `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements (`schema.sql`, `db.py:88`) retrofit
`kind` and `urls_filtered` onto volumes created before those columns existed — `CREATE TABLE IF
NOT EXISTS` alone won't alter an existing table, and `ADD COLUMN IF NOT EXISTS` is idempotent.

## `EMBED_DIM` — the pinned dimension

`EMBED_DIM = 384` (`db.py:20`) and the `vector(384)` column must match the active `EMBED_MODEL`
(default `BAAI/bge-small-en-v1.5`, 384 dims). Switching to a model with a different dimension is
a **migration of both** the constant and the schema (and a re-embed of the corpus) — the column
type is not auto-derived. See [[wiki/knowledge/rag-pipeline]].

## No pgvector-python dependency

Rather than pull in the `pgvector` Python adapter, embeddings are passed as text. `format_vector`
(`db.py:112`) renders a list of floats as a pgvector literal `"[0.1,0.2,...]"` using
`repr(float(v))`, and every query binds it as a **plain string cast `::vector`** in SQL. `repr`
may emit scientific notation (`1e-05`) for tiny magnitudes — pgvector's literal parser accepts it.

## Applying the schema (two idempotent paths)

1. **Compose init mount:** `db/schema.sql` is mounted into the pgvector container's
   `docker-entrypoint-initdb.d/`, so `docker compose up` initializes a fresh volume. See
   [[wiki/ops/docker-and-ci]].
2. **`ensure_schema(dsn)`** (`db.py:132`) runs the same `SCHEMA_SQL` (all `IF NOT EXISTS`) to
   self-initialize non-compose deployments and integration tests.

Both are idempotent and safe to run repeatedly. `PgCrawlSink` calls `ensure_schema` in its
constructor so a crawl never hits a missing table.

## Connections + the lazy driver

`psycopg` is an optional extra (`pip install 'copilot[postgres]'`) imported lazily in `_psycopg`
(`db.py:99`); a missing driver raises `PostgresNotInstalled` with an install hint rather than a
bare `ImportError`. This keeps the base package and the ~150 in-memory tests free of the driver.
`connect(dsn)` (`db.py:122`) opens a sync connection and `connect_async(dsn)` (`db.py:127`) an
async one; the caller owns the `with` / `async with` lifetime. Every Pg code path — plan store,
knowledge index, crawler sink — funnels through this one module so DSN handling and the driver
import live in one place.

## See also

- [[wiki/knowledge/rag-pipeline]] — `PgKnowledgeIndex` retrieval against `chunk`
- [[wiki/knowledge/crawler]] — how `site` / `document` / `chunk` / `crawl_run` get written
- [[wiki/security/guardrails]] — the single-use `plan` claim semantics
- [[wiki/ops/docker-and-ci]] — the pgvector container + init mount
- [[wiki/ops/configuration]] — `DATABASE_URL` and the store switch
- [[overview]]
