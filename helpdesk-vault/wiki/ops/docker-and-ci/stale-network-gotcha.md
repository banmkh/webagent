---
type: ops
tags: [ops, docker, compose, networking, incident]
updated: 2026-07-16
status: current
sources: ["docker-compose.yml"]
---

# Stale-Network Gotcha (incident 2026-07-16)

A long-running container can sit on a **stale network object** that shares the compose
network's name: after `helpdesk_default` was recreated (repeated `compose up -d copilot`
cycles), `helpdesk-db-1` still pointed at the old one — `db` stopped resolving from copilot.

Symptoms: dashboard polls 500 with `psycopg.OperationalError: Name or service not known`;
**silent** part: the app lifespan catches the failed schema ensure and falls back to
in-memory plan/knowledge stores — pgvector corpus and durable plans invisible, no crash.

Diagnosis: `docker network inspect helpdesk_default` container list vs each container's own
`.NetworkSettings.Networks` claim — a mismatch is the tell.

Fix: `docker compose up -d --force-recreate db` (volume-safe), then restart copilot.
`docker network connect` is NOT enough — it attaches without the `db` service alias.

Back: [[wiki/ops/docker-and-ci]]
