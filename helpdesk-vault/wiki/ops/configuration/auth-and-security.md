---
type: ops
tags: [ops, configuration, environment, secrets]
updated: 2026-08-26
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# Auth & Security Config

| Variable | Default | Purpose |
|----------|---------|---------|
| `COPILOT_SERVICE_TOKEN` | *(empty)* | Shared-secret bearer for `/v1/chat` and `/v1/confirm`. **Always required for `/v1/admin/*`, even in dev.** If unset: non-admin routes pass through, and startup emits a WARNING. |
| `COPILOT_DEV_MODE` | `true` | `false` = production enforcement: requires a *strong* `DEV_VERIFY_CODE` (≥6 chars, not `000000`) and rejects the stub 2FA verifier. |
| `DEV_VERIFY_CODE` | `000000` | Dev-mode **fallback** L3 code (since 2026-08-26 the real factor is the per-plan challenge; see [[wiki/security/guardrails/verification]]). |
| `COPILOT_VERIFY_PEPPER` | *(service token)* | HMAC key for stored L3 challenge digests. Set explicitly in production. |
| `COPILOT_VERIFY_MAX_ATTEMPTS` | `3` | Wrong challenge codes tolerated before the plan is burned (`blocked verification_locked`). |
| `PLAN_TTL_SECONDS` | `900` | Validity window for a pending plan. |
| `COPILOT_CORS_ORIGINS` | *(empty)* | Comma-separated allowed origins; empty = no CORS headers emitted. |
| `HOST_API_BASE_URL` | `http://localhost:8000` (compose: `http://host.docker.internal:8000`) | Base URL of the host application's API, used by the execute adapter. |

Enforcement + tiers: [[wiki/security/sensitivity-model]], [[wiki/security/guardrails]]; execute adapter: [[wiki/concepts/actions-and-adapters]].

Part of [[wiki/ops/configuration]].
