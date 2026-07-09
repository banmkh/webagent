---
slug: sess-b3-crawler-pgvector
branch: feature/sess-b3
status: shipped
---

# Plan — Crawler + per-site Postgres/pgvector persistence (slice 4)

Implementation contract for TASK.md (worktree B, `feature/sess-b3`). Baseline: `pytest` = **150 passed**.
Backend only — `src/copilot/**`, `tests/**`, `Dockerfile`, `docker-compose.yml`, `.env.example`, `docs/`.
Never `widget/**`, `actions.py`, `guardrails.py`, `sensitivity.py`.

## Design decisions (locked)

1. **One DB driver, lazy-imported, optional extra.** Add `psycopg[binary]` under a new `[postgres]`
   extra and import it *inside* the Pg classes' constructors (mirrors the `fastembed`/`embeddings`
   pattern). The base test env never imports psycopg; `DATABASE_URL` unset keeps the pure in-memory
   path. Plan store uses `psycopg.AsyncConnection` (async confirm hot path); knowledge index + crawler
   use sync `psycopg.connect` (retrieve_node is sync and runs in LangGraph's threadpool under
   `ainvoke`; the crawler is a batch job). No connection pool — short-lived per-op connections
   (`with` blocks); documented as adequate for the single-worker dev deployment.

2. **`DATABASE_URL` is the single switch.** Set → Pg plan store + `PgKnowledgeIndex`; unset → current
   `InMemoryPlanStore` + in-memory `Retriever`. Chosen in `app.lifespan` and `init_knowledge_index`.
   All 150 existing tests run with it unset and are untouched.

3. **Vectors as text literals, no pgvector-python dep.** Format an embedding as `'[f,f,...]'` and cast
   `::vector` in SQL; cosine similarity = `1 - (embedding <=> $q::vector)`. Retrieval mirrors the
   in-memory `Retriever`: cosine top-K, then filter `score >= kb_min_score` (same abstain contract).
   Schema pins `vector(384)` to the default `BAAI/bge-small-en-v1.5`; changing `EMBED_MODEL` to a
   different dim requires a schema change (documented). **Index = HNSW, not ivfflat**: ivfflat needs a
   training set and its default single-probe scan misses on a freshly-crawled small corpus (the compose
   smoke caught exactly this — retrieval returned nothing until the index was swapped to HNSW, which
   needs no training and gives good recall at any row count).

4. **Schema via BOTH initdb mount AND idempotent `ensure_schema()`.** `db/schema.sql` is mounted into
   the pgvector container's `docker-entrypoint-initdb.d/` (auto-applied on a fresh volume for
   `docker compose up`). `ensure_schema()` (CREATE EXTENSION/TABLE IF NOT EXISTS) is also called by the
   crawler before writing and by app startup in Pg mode, so non-compose deploys and integration tests
   self-initialize. Idempotent either way.

5. **Atomic single-use claim in SQL, TTL in SQL.** `PgPlanStore.claim_plan` =
   `UPDATE plan SET claimed=true WHERE id=$1 AND session_ref=$2 AND claimed=false AND expires_at>now()
   RETURNING ...`. 0 rows → follow-up `SELECT` scoped to `(id, session_ref)`: row exists →
   `PlanConflict` (already claimed or expired); no row → `PlanNotFound`. Matches `InMemoryPlanStore`
   semantics exactly (`get_plan`/`claim_plan` raise the same exceptions; returned dict carries
   `action_name`/`action_args` + parity fields incl. a derived `status`). Concurrent double-confirm:
   the DB row lock on the conditional UPDATE guarantees exactly one winner.

6. **SSRF guard re-resolves and rejects on every fetch.** `assert_url_allowed(url)`: scheme in
   {http,https}; `socket.getaddrinfo` the host; reject if ANY resolved IP is
   loopback/private/link-local/reserved/multicast/unspecified (`ipaddress` classification). Applied to
   `base_url` AND every discovered URL before fetching (defeats DNS-rebind + redirect-to-internal). The
   IP classifier is a pure function → unit-tested without network.

7. **Crawler is injectable for offline tests.** `crawl_site(base_url, *, fetch, sink, embedder, cfg)`
   takes a `fetch(url)->(status,content_type,text)` callable and a `CrawlSink` protocol (upsert
   document / replace chunks). Unit tests drive the whole crawl over local HTML/XML fixtures with a
   fake fetch + in-memory sink + fake embedder (no network, no DB). `PgCrawlSink` is the real
   implementation; the admin endpoint/CLI wire the real `httpx` fetch + `PgCrawlSink` + `FastEmbed`.
   Upsert-by-hash: `should_reindex(old_hash, new_hash)` is a pure function; unchanged → skip re-embed
   (counts `pages_skipped`).

8. **Admin auth: token REQUIRED even in dev.** New `verify_admin_token` dependency: no `Bearer` header
   → 401; `cfg.service_token` empty → 401 (admin cannot be authenticated on an unconfigured instance);
   else constant-comparison. Distinct from `/v1/chat`'s dev pass-through. The CLI
   (`python -m copilot.crawl <base_url>`) is the unauthenticated local-operator path.

## Layout / deliverables

- `src/copilot/config.py` — `database_url` (`DATABASE_URL`, default ""), `crawl_max_pages`
  (`CRAWL_MAX_PAGES`, 50), `crawl_timeout` (`CRAWL_TIMEOUT`, 10.0), `crawl_user_agent`. Keys docstring.
- `src/copilot/db.py` — DSN plumbing, `SCHEMA_SQL`, sync `ensure_schema()`, sync/async connection
  helpers, lazy psycopg import + a friendly error if the extra is missing.
- `src/copilot/store.py` — add `PgPlanStore` (async psycopg) next to `InMemoryPlanStore`.
- `src/copilot/knowledge/pg_index.py` — `PgKnowledgeIndex.retrieve(query)->[(Chunk,score)]` (embeds
  query, pgvector cosine top-K, `min_score` filter). `knowledge/index.py` branches on `database_url`.
- `src/copilot/crawl/` — `__init__`, `__main__` (CLI), `ssrf.py`, `discovery.py` (robots→sitemap→BFS),
  `extract.py` (html→text via `html2text` [new `[crawl]` extra] + `<title>` + `content_hash`),
  `crawler.py` (`crawl_site`, `CrawlSink`, `PgCrawlSink`, `should_reindex`, `CrawlResult`).
- `src/copilot/app.py` — Pg-vs-memory wiring in lifespan; `POST /v1/admin/crawl` + `verify_admin_token`.
- `db/schema.sql` — site/document/chunk(vector 384)/plan + ivfflat cosine index + unique constraints.
- `docker-compose.yml` — add `db` (`pgvector/pgvector:pg16`), healthcheck, pgdata volume, schema mount;
  wire `DATABASE_URL` + `COPILOT_SERVICE_TOKEN` into the api service, `depends_on: db healthy`.
- `.env.example`, `Dockerfile` (install `[postgres]` extra at runtime), `docs/` notes.
- `tests/` — `test_ssrf.py`, `test_crawl.py` (discovery/caps/upsert-by-hash, offline), `test_admin_crawl.py`
  (401 without token), `test_pg_integration.py` (skips cleanly when `DATABASE_URL` unset).

## Non-negotiables preserved
Level non-downgrade, IDOR arg rejection, fresh-context re-derive, single-use claim, L3 lock — all live
in `actions.py`/`guardrails.py`/`graph.run_confirm`, which this slice does NOT touch. The Pg plan store
only changes *where* plans live, not the confirm invariants. Fail-closed on admin auth. SSRF fail-closed.

## Acceptance
- 150 existing tests green with `DATABASE_URL` unset; new offline unit tests green; integration tests
  skip cleanly without a DB.
- `docker compose up` → crawl a locally-served fixture site → ask a question → grounded answer + citation.
