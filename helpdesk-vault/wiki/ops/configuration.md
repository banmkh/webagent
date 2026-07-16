---
type: ops
tags: [ops, configuration, environment, secrets]
updated: 2026-07-16
status: current
sources: [".env.example", "docker-compose.yml", "src/copilot/config.py"]
---

# Configuration

**TL;DR:** The co-pilot is configured entirely through ~30 environment variables,
grouped by concern. Almost every variable has a safe default; the ones that
matter most in production are `COPILOT_SERVICE_TOKEN`, `COPILOT_DEV_MODE=false`,
and `DATABASE_URL`. `.env` is gitignored and carries live secrets — never commit it.

## By concern

- [[wiki/ops/configuration/how-config-is-loaded]] — env loading order + secrets discipline.
- [[wiki/ops/configuration/llm-keys]] — key, models, base-URL override, token caps.
- [[wiki/ops/configuration/site-profile]] — operator prompt framing (single-tenant).
- [[wiki/ops/configuration/auth-and-security]] — service token, dev mode, verify code, CORS, host API.
- [[wiki/ops/configuration/knowledge-and-rag]] — corpus dir, top-K, min score, embed model, `DATABASE_URL`.
- [[wiki/ops/configuration/eval-critic]] — `EVAL_*` critic switches and thresholds.
- [[wiki/ops/configuration/crawl]] — page budget, timeouts, gates, dev SSRF relax.
- [[wiki/ops/configuration/user-auth-jwt]] — the CDP-style JWT gate vars.

## See also

- [[wiki/ops/docker-and-ci]] — how these vars are wired in compose and the image
- [[wiki/security/sensitivity-model]] · [[wiki/security/ssrf-defense]] · [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/database]]
- [[wiki/concepts/abstain-and-critic]] · [[wiki/llm/provider-and-models]] · [[overview]]
