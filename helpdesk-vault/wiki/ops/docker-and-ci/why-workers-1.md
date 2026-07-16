---
type: ops
tags: [ops, docker, deployment]
updated: 2026-07-16
status: current
sources: ["Dockerfile", "docker-compose.yml"]
---

# Why `--workers 1`

Single worker is deliberate. The default plan store is **in-memory and
single-process**; multiple uvicorn workers would each hold their own store and
break the single-use-plan guarantee (a plan created in worker A is invisible to
worker B, and the atomic single-use claim can't span processes).

Worker count can be raised **once `DATABASE_URL` is set**, because the Postgres
plan store's atomic SQL claim holds across workers and even across containers. See
[[wiki/security/sensitivity-model]] and [[wiki/knowledge/database]].

Part of [[wiki/ops/docker-and-ci]].
