---
type: ops
tags: [ops, docker, deployment]
updated: 2026-07-16
status: current
sources: ["Dockerfile", ".env.example"]
---

# Local Bare-Metal Dev

For iterating without Docker:

1. `cp .env.example .env`, then set `OPENROUTER_API_KEY` and `HOST_API_BASE_URL`.
2. `python3 -m venv .venv` and `pip install -e ".[dev]"`.
3. `uvicorn copilot.app:app --reload`.
4. `pytest -q` to run tests.

A bare `[dev]` install (no `DATABASE_URL`) runs the **in-memory path**; the
Postgres integration tests skip themselves when `DATABASE_URL` is unset. To
exercise the full persistence path locally, `docker compose up` (which sets
`DATABASE_URL` for you). See [[wiki/ops/testing/offline-strategy]] for the skip
behavior.

Part of [[wiki/ops/docker-and-ci]].
