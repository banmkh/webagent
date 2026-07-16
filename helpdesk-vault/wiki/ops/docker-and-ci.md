---
type: ops
tags: [ops, docker, ci, deployment, compose]
updated: 2026-07-09
status: current
sources: ["Dockerfile", "docker-compose.yml", "db/schema.sql", ".env.example"]
---

# Docker & CI

**TL;DR:** A two-stage Dockerfile bakes the ONNX embedding model into the image at build time and runs the full pytest suite in the builder stage — so a built image *is* a passed CI gate. The runtime stage is non-root, single-worker (deliberately, because the in-memory plan store is single-process), and health-checked. `docker-compose.yml` wires the co-pilot service to a `pgvector/pgvector:pg16` database with an initdb schema mount.

## The two-stage Dockerfile

### Builder stage (`python:3.12-slim`)

1. **Bakes the embedding model FIRST, before any source is copied**: installs the pinned `fastembed` and instantiates `TextEmbedding('BAAI/bge-small-en-v1.5')` so the ONNX weights download into `HF_HOME=/opt/hf-cache`. Ordering matters: with the bake above the source `COPY`, the model layer is cached across code edits — previously every source change re-downloaded the model, and a HuggingFace outage (504s, 2026-07-16) blocked the whole test gate. It also means the **runtime image needs no network** to embed — critical for an air-gapped or egress-restricted deploy. See [[wiki/knowledge/rag-pipeline]].
2. Copies `pyproject.toml`, `src/`, `tests/`, `manifests/`, and `examples/`.
3. `pip install -e ".[dev,embeddings,postgres,crawl]"` — all optional extras, including dev/test deps (keep the standalone fastembed pin in step 1 in sync with the `[embeddings]` extra).
4. Runs `python -m pytest -q` **in the builder**. This is the CI gate: see [[wiki/ops/testing]]. If tests fail, the image never builds.

### Runtime stage (`python:3.12-slim`)

- Creates and runs as a **non-root** user `copilot`.
- Copies `src/` and `helpdesk-vault/knowledge/` (the seed knowledge base).
- Copies the baked `/opt/hf-cache` from the builder.
- Installs `.[embeddings,postgres,crawl]` — **no dev extras**.
- `EXPOSE 8095`; `HEALTHCHECK` hits `/healthz`.
- `CMD uvicorn copilot.app:app --host 0.0.0.0 --port 8095 --workers 1`.

### Why `--workers 1`

Single worker is deliberate. The default plan store is **in-memory and single-process**; multiple uvicorn workers would each hold their own store and break the single-use-plan guarantee (a plan created in worker A is invisible to worker B, and the atomic single-use claim can't span processes). Worker count can be raised **once `DATABASE_URL` is set**, because the Postgres plan store's atomic SQL claim holds across workers and even across containers. See [[wiki/security/sensitivity-model]] and [[wiki/knowledge/database]].

## docker-compose.yml

Two services:

### `copilot`

- `build .`, port `8095:8095`.
- `depends_on: db` with condition `service_healthy`.
- `extra_hosts: host.docker.internal:host-gateway` — so the execute adapter can reach a host application running on the Docker host.
- `restart: unless-stopped`, healthcheck on `/healthz`.
- `DATABASE_URL` is **hardcoded** in compose to `postgresql://copilot:copilot@db:5432/copilot` (so compose always runs the Postgres-backed path); the remaining env vars are passed through from the environment with defaults. Full var reference: [[wiki/ops/configuration]].

### `db`

- Image `pgvector/pgvector:pg16` (Postgres 16 with the `vector` extension).
- User / password / database all `copilot`.
- Volume `pgdata` for persistence.
- `./db/schema.sql` mounted at `/docker-entrypoint-initdb.d/01-schema.sql:ro` — Postgres auto-applies it on a **fresh** volume. For an already-initialized volume, the app's `ensure_schema()` covers the schema on startup. See [[wiki/knowledge/database]].
- Healthcheck via `pg_isready`.

The default compose credentials are for local development only — production must supply real secrets, and `.env` (which carries live secrets) is gitignored and must never be committed. See [[wiki/ops/configuration]].

## Local bare-metal dev

For iterating without Docker:

1. `cp .env.example .env`, then set `OPENROUTER_API_KEY` and `HOST_API_BASE_URL`.
2. `python3 -m venv .venv` and `pip install -e ".[dev]"`.
3. `uvicorn copilot.app:app --reload`.
4. `pytest -q` to run tests.

A bare `[dev]` install (no `DATABASE_URL`) runs the **in-memory path**; the Postgres integration tests skip themselves when `DATABASE_URL` is unset. To exercise the full persistence path locally, `docker compose up` (which sets `DATABASE_URL` for you). See [[wiki/ops/testing]] for the skip behavior.

## Endpoints exposed

`POST /v1/chat`, `POST /v1/chat/stream` (SSE), `POST /v1/confirm/{plan_id}`, `POST /v1/admin/crawl`, `POST /v1/admin/ingest`, `GET /dashboard`, `GET /healthz`. Detailed in [[wiki/architecture/http-api]].

## See also

- [[wiki/ops/configuration]] — every environment variable
- [[wiki/ops/testing]] — the CI gate that runs inside the builder
- [[wiki/knowledge/database]] — the schema, plan store, and pgvector index
- [[wiki/knowledge/rag-pipeline]] — the baked bge-small embedder
- [[wiki/architecture/http-api]] — the endpoints served
- [[wiki/security/sensitivity-model]] — the single-use plan guarantee behind `--workers 1`
- [[overview]]
