---
type: ops
tags: [ops, configuration, environment, secrets]
updated: 2026-07-16
status: current
sources: [".env.example", "docker-compose.yml", "src/copilot/config.py"]
---

# How Config Is Loaded

Variables are read from the process environment (in local dev, from `.env`,
copied from `.env.example`). Under Docker Compose, `DATABASE_URL` is hardcoded and
the rest pass through with their defaults. See [[wiki/ops/docker-and-ci]].

**Secrets discipline:** `.env` holds live secrets (the OpenRouter key, the service
token) and is gitignored. Never commit it, never paste key values into the wiki,
PRs, or logs. The live `.env` additionally sets `COPILOT_MAX_TOKENS` and
`CRAWL_ALLOW_PRIVATE` beyond the example.

Almost every variable has a safe default; the ones that matter most in production
are `COPILOT_SERVICE_TOKEN`, `COPILOT_DEV_MODE=false`, and `DATABASE_URL`.

Part of [[wiki/ops/configuration]].
