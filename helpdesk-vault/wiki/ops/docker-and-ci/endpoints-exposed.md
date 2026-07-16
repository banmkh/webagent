---
type: ops
tags: [ops, docker, deployment]
updated: 2026-07-16
status: current
sources: ["docker-compose.yml"]
---

# Endpoints Exposed

`POST /v1/chat`, `POST /v1/chat/stream` (SSE), `POST /v1/confirm/{plan_id}`,
`POST /v1/admin/crawl`, `POST /v1/admin/ingest`, `GET /dashboard`, `GET /healthz`.

Detailed in [[wiki/architecture/http-api]].

Part of [[wiki/ops/docker-and-ci]].
