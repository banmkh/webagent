---
type: knowledge
tags: [postgres, schema, plan-store, migrations]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py", "db/schema.sql"]
---

# Schema — `plan` / `crawl_run`

**`plan`** — `id UUID PK`, `action_name`, `action_args JSONB DEFAULT '{}'`, `sensitivity INT`,
`session_ref DEFAULT ''`, `correlation_id DEFAULT ''`, `expires_at`, **`claimed BOOLEAN DEFAULT
false`**, `created_at`. This is the **single-use claim row** behind the two-step confirm flow: a
stored plan is executed at most once via an atomic claim (`UPDATE ... SET claimed = true WHERE id =
… AND NOT claimed`) and expires at `expires_at`. Full semantics: [[wiki/security/guardrails]].

**`crawl_run`** — `id`, `base_url`, `domain DEFAULT ''`, `kind DEFAULT 'crawl'` (`crawl | ingest`),
`status DEFAULT 'running'` (`running | done | failed`), live counters `urls_discovered`,
`pages_fetched`, `pages_skipped`, `chunks_indexed`, `urls_filtered`, `error DEFAULT ''`,
`started_at`, `finished_at NULL`. **Updated live during a run** so the [[wiki/knowledge/crawler|/dashboard]]
watches counters climb. Index `crawl_run_started_idx` on `(started_at DESC)` serves the runs table.

Two `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements (`schema.sql`, `db.py:88`) retrofit `kind`
and `urls_filtered` onto pre-existing volumes — `CREATE TABLE IF NOT EXISTS` alone won't alter an
existing table, and `ADD COLUMN IF NOT EXISTS` is idempotent.

Back to [[wiki/knowledge/database]].
