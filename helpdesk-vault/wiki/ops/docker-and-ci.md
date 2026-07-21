---
type: ops
tags: [ops, docker, ci, deployment, compose]
updated: 2026-07-16
status: current
sources: ["Dockerfile", "docker-compose.yml", "db/schema.sql", ".env.example"]
---

# Docker & CI

**TL;DR:** A two-stage Dockerfile bakes the ONNX embedding model into the image at
build time and runs the full pytest suite in the builder stage — so a built image
*is* a passed CI gate. The runtime stage is non-root, single-worker (deliberately,
because the in-memory plan store is single-process), and health-checked.
`docker-compose.yml` wires the co-pilot to a `pgvector/pgvector:pg16` database.

## Contents

- [[wiki/ops/docker-and-ci/dockerfile-builder-stage]] — model bake, install, pytest gate.
- [[wiki/ops/docker-and-ci/dockerfile-runtime-stage]] — non-root, baked cache, uvicorn CMD.
- [[wiki/ops/docker-and-ci/why-workers-1]] — single-worker rationale + when to scale up.
- [[wiki/ops/docker-and-ci/compose]] — the `copilot` + `db` services and schema mount.
- [[wiki/ops/docker-and-ci/local-bare-metal-dev]] — iterating without Docker.
- [[wiki/ops/docker-and-ci/endpoints-exposed]] — the HTTP endpoints served.
- [[wiki/ops/docker-and-ci/stale-network-gotcha]] — db on a stale same-name network → silent in-memory fallback.

## See also

- [[wiki/ops/configuration]] — every environment variable
- [[wiki/ops/testing]] — the CI gate that runs inside the builder
- [[wiki/knowledge/database]] · [[wiki/knowledge/rag-pipeline]] · [[wiki/architecture/http-api]] · [[wiki/security/sensitivity-model]] · [[overview]]
