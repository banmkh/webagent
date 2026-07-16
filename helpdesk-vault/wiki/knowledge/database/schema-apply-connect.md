---
type: knowledge
tags: [postgres, schema, migrations, driver]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py", "db/schema.sql"]
---

# Applying the schema + connections

**Two idempotent apply paths:**

1. **Compose init mount:** `db/schema.sql` is mounted into the pgvector container's
   `docker-entrypoint-initdb.d/`, so `docker compose up` initializes a fresh volume. See
   [[wiki/ops/docker-and-ci]].
2. **`ensure_schema(dsn)`** (`db.py:132`) runs the same `SCHEMA_SQL` (all `IF NOT EXISTS`) to
   self-initialize non-compose deployments and integration tests.

Both are idempotent and safe to run repeatedly. `PgCrawlSink` calls `ensure_schema` in its
constructor so a crawl never hits a missing table.

**Connections + the lazy driver:** `psycopg` is an optional extra (`copilot[postgres]`) imported
lazily in `_psycopg` (`db.py:99`); a missing driver raises `PostgresNotInstalled` with an install
hint rather than a bare `ImportError`. This keeps the base package and the ~150 in-memory tests free
of the driver. `connect(dsn)` (`db.py:122`) opens a sync connection and `connect_async(dsn)`
(`db.py:127`) an async one; the caller owns the lifetime. Every Pg code path — plan store, knowledge
index, crawler sink — funnels through this one module.

Back to [[wiki/knowledge/database]].
