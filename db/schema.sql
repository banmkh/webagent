-- Copilot Postgres/pgvector schema.
--
-- Applied two ways (both idempotent, kept in sync with src/copilot/db.py SCHEMA_SQL):
--   1. Mounted into the pgvector container's docker-entrypoint-initdb.d/ (see
--      docker-compose.yml) — auto-run once on a fresh pgdata volume.
--   2. ensure_schema() at crawl time / app startup for non-compose deploys + tests.
--
-- The embedding dimension (384) is pinned to the default EMBED_MODEL
-- (BAAI/bge-small-en-v1.5). Changing EMBED_MODEL to a different dimension requires
-- migrating both this file and db.py EMBED_DIM.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS site (
    id          UUID PRIMARY KEY,
    domain      TEXT UNIQUE NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document (
    id            UUID PRIMARY KEY,
    site_id       UUID NOT NULL REFERENCES site(id) ON DELETE CASCADE,
    url           TEXT NOT NULL,
    title         TEXT NOT NULL DEFAULT '',
    content_hash  TEXT NOT NULL,
    fetched_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (site_id, url)
);

CREATE TABLE IF NOT EXISTS chunk (
    id           UUID PRIMARY KEY,
    document_id  UUID NOT NULL REFERENCES document(id) ON DELETE CASCADE,
    ord          INT NOT NULL,
    text         TEXT NOT NULL,
    source       TEXT NOT NULL,
    title        TEXT NOT NULL DEFAULT '',
    embedding    vector(384) NOT NULL
);

-- HNSW (not ivfflat): no training set required and good recall regardless of row
-- count, so a freshly-crawled small corpus retrieves correctly. Cosine ops.
CREATE INDEX IF NOT EXISTS chunk_embedding_cos_idx
    ON chunk USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS plan (
    id              UUID PRIMARY KEY,
    action_name     TEXT NOT NULL,
    action_args     JSONB NOT NULL DEFAULT '{}'::jsonb,
    sensitivity     INT NOT NULL,
    session_ref     TEXT NOT NULL DEFAULT '',
    correlation_id  TEXT NOT NULL DEFAULT '',
    expires_at      TIMESTAMPTZ NOT NULL,
    claimed         BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- L3 second factor: HMAC digest of the one-time challenge code ('' = none
    -- issued) and the number of wrong codes seen so far (plan burns at the cap).
    verify_hash     TEXT NOT NULL DEFAULT '',
    verify_attempts INT NOT NULL DEFAULT 0,
    -- Snapshot of the HOST-supplied tool spec the plan was made from (per-request
    -- catalog); NULL for plans planned against the static manifest.
    tool_spec       JSONB
);
-- Upgrade path for volumes created before the challenge columns existed.
ALTER TABLE plan ADD COLUMN IF NOT EXISTS verify_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE plan ADD COLUMN IF NOT EXISTS verify_attempts INT NOT NULL DEFAULT 0;
ALTER TABLE plan ADD COLUMN IF NOT EXISTS tool_spec JSONB;

-- Versioned site profiles (F1 Phase 4): framing text drafted (e.g. LLM-generated) then
-- human-activated; at most one active at a time. Warmed into the site_profile() singleton.
CREATE TABLE IF NOT EXISTS site_profile (
    id            UUID PRIMARY KEY,
    version       INT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft',    -- draft | active
    source        TEXT NOT NULL DEFAULT 'drafted',  -- drafted | manual
    profile       JSONB NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at  TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS site_profile_version_idx ON site_profile (version);
CREATE UNIQUE INDEX IF NOT EXISTS site_profile_one_active_idx
    ON site_profile ((status)) WHERE status = 'active';

-- Open-web extension personal tokens (token_store.py). Only sha256(secret) is stored; the
-- plaintext is shown once at mint time. user_ref is always "ext-user:<input>".
CREATE TABLE IF NOT EXISTS extension_token (
    token_id    TEXT PRIMARY KEY,
    token_hash  TEXT NOT NULL,
    user_ref    TEXT NOT NULL,
    label       TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ,
    revoked_at  TIMESTAMPTZ
);

-- Extension accounts (accounts.py). pw_hash = scrypt$N$r$p$salt$key; usernames are lowercase.
CREATE TABLE IF NOT EXISTS ext_account (
    id           UUID PRIMARY KEY,
    username     TEXT NOT NULL UNIQUE,
    pw_hash      TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    daily_quota  INT,
    disabled_at  TIMESTAMPTZ
);
-- Daily quota counters per identity (ext-user:/ext-guest:, plus the shared ext-guest:* row).
CREATE TABLE IF NOT EXISTS ext_usage (
    user_ref  TEXT NOT NULL,
    day       TEXT NOT NULL,
    messages  INT NOT NULL DEFAULT 0,
    cost_usd  DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (user_ref, day)
);
-- Server-side conversation history (accounts only), pruned after COPILOT_EXT_HISTORY_DAYS.
CREATE TABLE IF NOT EXISTS ext_history (
    id        UUID PRIMARY KEY,
    user_ref  TEXT NOT NULL,
    ts        TIMESTAMPTZ NOT NULL DEFAULT now(),
    role      TEXT NOT NULL,
    text      TEXT NOT NULL,
    meta      JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS ext_history_user_ts_idx ON ext_history (user_ref, ts);
CREATE INDEX IF NOT EXISTS extension_token_user_idx ON extension_token (user_ref);
-- Per-answer user feedback (extension). One row per (user_ref, turn_id): a later vote replaces it.
-- Never page content: rating, fixed reason codes, a short masked note, the site origin.
CREATE TABLE IF NOT EXISTS ext_feedback (
    user_ref        TEXT NOT NULL,
    turn_id         TEXT NOT NULL,
    rating          TEXT NOT NULL,
    reasons         JSONB NOT NULL DEFAULT '[]'::jsonb,
    note            TEXT NOT NULL DEFAULT '',
    origin          TEXT NOT NULL DEFAULT '',
    outcome         TEXT NOT NULL DEFAULT '',
    client_version  TEXT NOT NULL DEFAULT '',
    ts              TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_ref, turn_id)
);
CREATE INDEX IF NOT EXISTS ext_feedback_ts_idx ON ext_feedback (ts);
-- Admins of /admin/users (admin_users.py): created on the server only. Sessions keep a sha256.
CREATE TABLE IF NOT EXISTS admin_user (
    username     TEXT PRIMARY KEY,
    pw_hash      TEXT NOT NULL,
    must_change  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS admin_session (
    session_hash  TEXT PRIMARY KEY,
    username      TEXT NOT NULL REFERENCES admin_user (username) ON DELETE CASCADE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at    TIMESTAMPTZ NOT NULL
);

-- Observability: one row per crawl invocation, updated live during the crawl so a
-- monitoring dashboard can watch discovery/fetch/embed counts climb in real time.
CREATE TABLE IF NOT EXISTS crawl_run (
    id              UUID PRIMARY KEY,
    base_url        TEXT NOT NULL,
    domain          TEXT NOT NULL DEFAULT '',
    kind            TEXT NOT NULL DEFAULT 'crawl',    -- crawl | ingest
    status          TEXT NOT NULL DEFAULT 'running',  -- running | done | failed
    urls_discovered INT NOT NULL DEFAULT 0,
    pages_fetched   INT NOT NULL DEFAULT 0,
    pages_skipped   INT NOT NULL DEFAULT 0,
    chunks_indexed  INT NOT NULL DEFAULT 0,
    urls_filtered   INT NOT NULL DEFAULT 0,
    error           TEXT NOT NULL DEFAULT '',
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ
);

ALTER TABLE crawl_run ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'crawl';
ALTER TABLE crawl_run ADD COLUMN IF NOT EXISTS urls_filtered INT NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS crawl_run_started_idx ON crawl_run (started_at DESC);
