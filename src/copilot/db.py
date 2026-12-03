"""Shared Postgres/pgvector plumbing: lazy driver import, DSN, schema, connections.

`psycopg` is an optional extra (`pip install 'copilot[postgres]'`) imported lazily
here so the base package (and the 150 in-memory tests) never require it. Every Pg
code path — plan store, knowledge index, crawler sink — funnels its connections
through this module so the driver import and DSN handling live in one place.

Schema is applied two ways (see docs / plan): `db/schema.sql` is mounted into the
pgvector container's docker-entrypoint-initdb.d/ for `docker compose up`, and
`ensure_schema()` (CREATE ... IF NOT EXISTS) self-initializes non-compose deploys
and integration tests. Both are idempotent.
"""

from __future__ import annotations

from typing import Any

# Embedding dimension is pinned to the default EMBED_MODEL (BAAI/bge-small-en-v1.5).
# Changing EMBED_MODEL to a different dimension requires migrating this + schema.sql.
EMBED_DIM = 384

SCHEMA_SQL = f"""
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
    embedding    vector({EMBED_DIM}) NOT NULL
);

-- HNSW (not ivfflat): no training set required and good recall regardless of row
-- count, so a freshly-crawled small corpus retrieves correctly. Cosine ops.
CREATE INDEX IF NOT EXISTS chunk_embedding_cos_idx
    ON chunk USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS plan (
    id              UUID PRIMARY KEY,
    action_name     TEXT NOT NULL,
    action_args     JSONB NOT NULL DEFAULT '{{}}'::jsonb,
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

-- Versioned site profiles (F1 Phase 4). Framing text only, stored as JSONB. A profile is
-- DRAFTED (e.g. LLM-generated from the site's description/docs) and only takes effect once a
-- human ACTIVATES it. At most one row is active at a time (partial unique index). The active
-- profile is warmed into the site_profile() singleton at startup and on activation. Single-tenant.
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
-- Enforce at most one active profile.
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
    meta      JSONB NOT NULL DEFAULT '{{}}'::jsonb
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
-- A 👎 with "send page context" ticked: the turn's steps as the agent saw them (request, result,
-- masked trace events) + the page when the user voted. Admin-only; pruned after
-- COPILOT_FEEDBACK_CASE_DAYS; deleted on 👍 / unticked box / account history clear.
CREATE TABLE IF NOT EXISTS ext_feedback_case (
    user_ref   TEXT NOT NULL,
    turn_id    TEXT NOT NULL,
    data       JSONB NOT NULL,
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_ref, turn_id)
);
CREATE INDEX IF NOT EXISTS ext_feedback_case_ts_idx ON ext_feedback_case (ts);

-- Observability: one row per crawl invocation. Updated live during the crawl so a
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

-- Additive for volumes created before these columns existed (CREATE ... IF NOT
-- EXISTS above won't alter an existing table); ADD COLUMN IF NOT EXISTS is idempotent.
ALTER TABLE crawl_run ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'crawl';
ALTER TABLE crawl_run ADD COLUMN IF NOT EXISTS urls_filtered INT NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS crawl_run_started_idx ON crawl_run (started_at DESC);
"""


class PostgresNotInstalled(RuntimeError):
    """Raised when a Pg code path is reached but the `postgres` extra is missing."""


def _psycopg() -> Any:
    """Import psycopg lazily, translating ImportError into a friendly message."""
    try:
        import psycopg  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise PostgresNotInstalled(
            "psycopg is not installed. Install the optional 'postgres' extra to use "
            "the Postgres plan store / knowledge index / crawler: "
            "pip install 'copilot[postgres]'"
        ) from exc
    return psycopg


def format_vector(values: list[float]) -> str:
    """Render an embedding as a pgvector text literal, e.g. '[0.1,0.2,...]'.

    Bound as a plain string and cast `::vector` in SQL, so no pgvector-python
    adapter dependency is needed. `repr(float)` may emit scientific notation for
    very small magnitudes (e.g. '1e-05') — pgvector's literal parser accepts it.
    """
    return "[" + ",".join(repr(float(v)) for v in values) + "]"


def connect(dsn: str) -> Any:
    """Open a sync psycopg connection (caller manages the `with` lifetime)."""
    return _psycopg().connect(dsn)


async def connect_async(dsn: str) -> Any:
    """Open an async psycopg connection (caller manages the `async with` lifetime)."""
    return await _psycopg().AsyncConnection.connect(dsn)


def ensure_schema(dsn: str) -> None:
    """Idempotently create the extension, tables, and index. Safe to call repeatedly."""
    with connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        conn.commit()
