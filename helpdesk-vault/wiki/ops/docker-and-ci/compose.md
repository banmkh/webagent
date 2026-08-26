---
type: ops
tags: [ops, docker, compose]
updated: 2026-08-26
status: current
sources: ["docker-compose.yml", "db/schema.sql"]
---

# docker-compose.yml

Two services.

### `copilot`

- `build .`, port `8095:8095`.
- `depends_on: db` with condition `service_healthy`.
- `extra_hosts: host.docker.internal:host-gateway` — so the execute adapter can
  reach a host application running on the Docker host.
- `restart: unless-stopped`, healthcheck on `/healthz`.
- `DATABASE_URL` is **hardcoded** to `postgresql://copilot:copilot@db:5432/copilot`
  (compose always runs the Postgres-backed path); other env vars pass through with
  defaults. Full reference: [[wiki/ops/configuration]].
- **LLM backend + token caps come from `.env`** (`COPILOT_LLM_BASE_URL`, `COPILOT_MODEL`,
  `COPILOT_MAX_TOKENS`, `COPILOT_CLASSIFY_MAX_TOKENS` — the last wired through on 2026-08-26,
  default 128). Compose interpolates them from `.env`, so `.env` is the single source of truth;
  `/set-llm <url> [model]` (`scripts/set_llm_endpoint.sh`) rewrites the two `KEY=` lines there
  and recreates the container. An untracked `docker-compose.override.yml` must **not** set these
  keys in `environment:` — it would silently shadow `.env` (that was the state until 2026-08-26).

### `db`

- Image `pgvector/pgvector:pg16` (Postgres 16 with the `vector` extension).
- User / password / database all `copilot`; volume `pgdata` for persistence.
- `./db/schema.sql` mounted at `/docker-entrypoint-initdb.d/01-schema.sql:ro` —
  auto-applied on a **fresh** volume. For an already-initialized volume, the app's
  `ensure_schema()` covers the schema on startup. See [[wiki/knowledge/database]].
- Healthcheck via `pg_isready`.
- `restart: unless-stopped` (added 2026-08-26 — the container had silently stayed `Exited`
  after a host reboot while `copilot` restarted, leaving the planner up with no plan store).

Default compose credentials are local-dev only; production must supply real
secrets, and `.env` is gitignored and must never be committed.

Part of [[wiki/ops/docker-and-ci]].
