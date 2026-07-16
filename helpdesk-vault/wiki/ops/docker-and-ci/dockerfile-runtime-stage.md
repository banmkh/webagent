---
type: ops
tags: [ops, docker, deployment]
updated: 2026-07-16
status: current
sources: ["Dockerfile"]
---

# Dockerfile — Runtime Stage (`python:3.12-slim`)

- Creates and runs as a **non-root** user `copilot`.
- Copies `src/` and `helpdesk-vault/knowledge/` (the seed knowledge base).
- Copies the baked `/opt/hf-cache` from the builder.
- Installs `.[embeddings,postgres,crawl]` — **no dev extras**.
- `EXPOSE 8095`; `HEALTHCHECK` hits `/healthz`.
- `CMD uvicorn copilot.app:app --host 0.0.0.0 --port 8095 --workers 1`.

On the single-worker choice, see [[wiki/ops/docker-and-ci/why-workers-1]].

Part of [[wiki/ops/docker-and-ci]].
