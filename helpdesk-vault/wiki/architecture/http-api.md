---
type: architecture
tags: [http, fastapi, api, auth, sse, streaming, endpoints]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# HTTP API

**TL;DR:** A FastAPI app (`src/copilot/app.py`) exposes public health, three service-token chat
endpoints, and an admin-token crawl / ingest / observability surface. Chat auth is dev-permissive
(open when no token is set); admin auth is fail-closed. All errors share one envelope, and the
plain and streaming chat endpoints are **byte-identical** (both go through `_run_chat_and_persist`).

- [[wiki/architecture/http-api/endpoints-chat]] — healthz + `/v1/chat`, `/chat/stream`, `/confirm`
- [[wiki/architecture/http-api/endpoints-admin]] — crawl / ingest / observability + public dashboard shell
- [[wiki/architecture/http-api/error-envelope]] — the one `{error, correlation_id}` shape
- [[wiki/architecture/http-api/auth-dependencies]] — service (dev-permissive) vs admin (fail-closed)
- [[wiki/architecture/http-api/auth-constant-time-drift]] — ⚠️ `!=` vs `compare_digest` timing gap
- [[wiki/architecture/http-api/lifespan]] — startup order: config, adapter, embedder, plan store
- [[wiki/architecture/http-api/cors]] — origins read at import time (restart to change)
- [[wiki/architecture/http-api/shared-chat-path]] — `_run_chat_and_persist` and plan persistence
- [[wiki/architecture/http-api/host-context-tokens]] — `auth_token` vs `api_token` forwarding
- [[wiki/architecture/http-api/streaming]] — SSE events and `_token_pieces` re-chunking
- [[wiki/architecture/http-api/request-models]] — the Pydantic request bodies

## See also

- [[wiki/architecture/agent-graph]] — `run_chat` / `run_confirm` behind these endpoints
- [[wiki/architecture/state-and-results]] — the `to_dict` body these endpoints return
- [[wiki/security/sensitivity-model]] — `validate_config` fail-fast and the L2/L3 confirm flow
- [[wiki/security/guardrails]] — plan store, DSN-safe logging, `run_confirm` invariants
- [[wiki/widget/streaming-client]] — how the widget consumes the SSE stream
- [[wiki/ops/configuration]] — the env vars these settings come from
- [[overview]]
