---
type: architecture
tags: [http, fastapi, api, auth, sse, streaming, endpoints]
updated: 2026-07-15
status: current
sources: ["src/copilot/app.py"]
---

# HTTP API

**TL;DR:** A FastAPI app (`src/copilot/app.py`) exposes public health, three service-token chat
endpoints, and an admin-token surface for crawl / ingest / observability. Chat auth is
dev-permissive (open when no token is configured); admin auth is fail-closed (a valid token is
required even in dev). All errors share one envelope, and the plain and streaming chat endpoints
return a **byte-identical** result because both go through `_run_chat_and_persist`.

## Endpoints

| Method | Path | Auth | Behavior |
|---|---|---|---|
| GET | `/healthz` | none | `{"status": "ok"}` (`src/copilot/app.py:169`). |
| POST | `/v1/chat` | service | Runs a chat turn; returns `result.to_dict()` as HTTP 200 (status lives in the body) (`app.py:301`). |
| POST | `/v1/chat/stream` | service | Server-Sent Events version of `/v1/chat` (`app.py:316`). |
| POST | `/v1/confirm/{plan_id}` | service | Executes a previously staged plan via `run_confirm` (`app.py:353`). |
| POST | `/v1/admin/crawl` | admin | Crawls a site into the knowledge index (`app.py:379`). |
| POST | `/v1/admin/ingest` | admin | Ingests supplied documents (no fetch) (`app.py:467`). |
| GET | `/dashboard` | **public HTML** | Serves the observability dashboard page (`app.py:550`). |
| GET | `/v1/admin/overview` | admin | Observability summary (`app.py:556`). |
| GET | `/v1/admin/runs` | admin | Crawl-run listing. |
| GET | `/v1/admin/plans` | admin | Staged/claimed plan listing. |
| GET | `/v1/admin/sites/{id}/documents` | admin | Documents for a site. |
| GET | `/v1/admin/documents/{id}` | admin | A single document. |

> The `/dashboard` **HTML page** is public, but every data call the page makes hits an
> `/v1/admin/*` endpoint carrying the admin token — the page shell is not sensitive, the data is.

## Error envelope

Every error response uses one shape, built by `_error` (`src/copilot/app.py:150`):

```json
{
  "error": { "code": "<snake_case>", "message": "<human>" },
  "correlation_id": "<uuid>"
}
```

`RequestValidationError` is caught and returned as **422** `invalid_request` (`app.py:163`).
`_AuthError` is caught by `auth_error_handler` (`app.py:157`) and returned as **401** with `code`
set to the exception's string and a correlation id taken from the `X-Correlation-ID` header (or a
fresh uuid).

## Two auth dependencies

Both dependencies read config **freshly per request** (so tests can flip env vars without a
restart), but they differ deliberately — and one difference is a security drift flag.

- **`verify_service_token`** (`src/copilot/app.py:50`) guards `/v1/chat`, `/v1/chat/stream`, and
  `/v1/confirm`. If **no** service token is configured it **allows the request through** (dev
  convenience; a startup WARNING is emitted). Otherwise it requires `Authorization: Bearer
  <token>`: a missing/mal-prefixed header raises `_AuthError("missing_token")`, a wrong token
  raises `_AuthError("invalid_token")`.

- **`verify_admin_token`** (`src/copilot/app.py:69`) guards all `/v1/admin/*`. A valid Bearer token
  is **required even in dev**: no header → 401 `missing_token`; and if **no** token is configured
  the endpoint is **fail-closed** (401 — admin cannot be authenticated on an unconfigured
  instance). It compares against the configured service token.

> ⚠️ Security drift — constant-time comparison. `verify_service_token` compares the token with a
> plain `!=` (**not** constant-time), while `verify_admin_token` uses `hmac.compare_digest`
> (constant-time). The admin path is the hardened one; the service path's `!=` is a
> timing-comparison gap worth closing. (An empty configured token can never match under
> `compare_digest`, which is what makes the admin path fail closed.)

## Lifespan sequence

The `asynccontextmanager` lifespan (`src/copilot/app.py:90`) runs, in order:

1. `load_config` → `validate_config` — **fail-fast** with `RuntimeError` on an unsafe production
   config (see [[wiki/security/sensitivity-model]] and [[wiki/ops/configuration]]).
2. Emit a WARNING if no service token is set.
3. `init_shared_adapter(host_api_base_url)` — the shared HTTP execution adapter
   ([[wiki/concepts/actions-and-adapters]]).
4. Build a `FastEmbedEmbedder` and `init_knowledge_index`. If this fails it logs a WARNING, leaves
   the embedder `None`, and questions will abstain rather than crash
   ([[wiki/knowledge/rag-pipeline]]).
5. Choose a plan store: `PgPlanStore` when `DATABASE_URL` is set (calling `ensure_schema` first, and
   logging only the exception **type** because psycopg errors can embed the DSN and credentials),
   otherwise `InMemoryPlanStore` ([[wiki/security/guardrails]]).

On shutdown it calls `close_shared_adapter`.

## CORS — import-time caveat

CORS middleware is configured at `src/copilot/app.py:139`. Unlike the per-request service token,
the allowed origins are read **at import time**, so changing `COPILOT_CORS_ORIGINS` requires a
**process restart** to take effect. An empty origin list installs **no** middleware at all.
Allowed methods are `GET, POST`; allowed headers are `Authorization`, `Content-Type`,
`X-Correlation-ID`; `max_age` is 600 seconds.

## Shared chat path — `_run_chat_and_persist`

Both `/v1/chat` and `/v1/chat/stream` call `_run_chat_and_persist` (`src/copilot/app.py`) so
their result is identical. It builds `{message, host_context, correlation_id}`, awaits `run_chat`,
and wraps any exception as `_ChatError("internal_error")`. When the returned status
is `needs_confirmation` or `needs_verification`, it persists the plan via
`store.create_plan(action_name, action_args, sensitivity_level (default 1), session_ref,
correlation_id, ttl_seconds=cfg.plan_ttl_seconds)` and stamps the returned `plan_id` into
`result.plan["plan_id"]`. A persistence failure surfaces as "Failed to persist plan". Because both
endpoints share this function, the plain and streaming responses are **byte-identical**.

### `host_context.api_token` — forwarding the user's session token

`HostContextModel` carries two tokens with different jobs. `auth_token` is the **`aud=copilot`
JWT**, verified locally (`auth.py`) to establish identity — see [[wiki/security/guardrails]] (user
auth). `api_token` is the user's **real host-session token**: the host's own API rejects the
copilot JWT, so this is the bearer forwarded on action calls so the host authenticates them *as the
user*. `_run_chat_and_persist` sets the ephemeral `auth_bearer` state key to `api_token` (preferred)
or `auth_token`, **only when the caller is verified**; `confirm` does the same for `run_confirm`.
Both tokens are `pop`-ped out of the `host_context` that reaches the nodes, and never logged or
persisted. The mechanism and its trust model are in [[wiki/concepts/host-actions]].

## Streaming details — SSE and `_token_pieces`

`_sse` (`src/copilot/app.py:274`) formats one event as `event: <name>\ndata: <json>\n\n`. The
`/v1/chat/stream` handler wraps its whole body in a try so a terminal event is **structurally
guaranteed**. Token deltas are emitted **only** when the final status is `answered` and the answer
is non-empty; then exactly one authoritative `result` event (or one `error`) closes the stream.

`_token_pieces(text, group=8)` (`src/copilot/app.py:279`) splits the answer into
whitespace-preserving 8-word chunks such that `"".join(pieces) == text` exactly. This is a
**documented v1 deviation** from the "stream token-by-token from the model" rule: because the LLM
client is non-streaming and the critic must finish first, the graph runs to completion and only
then is the finished answer re-chunked for a streamed feel. See [[wiki/llm/provider-and-models]]
and [[wiki/widget/streaming-client]].

## Request models

Pydantic models (`src/copilot/app.py:177`+):

- **`HostContextModel`** — `session_ref` / `user_ref` / `page_url`, all defaulting to `""`.
- **`ChatRequest`** — `message` + `host_context`.
- **`ConfirmRequest`** — `host_context` + `code=""` (the second-factor code for L3).
- **`CrawlRequest`** — `base_url`, `include_paths=[]`, `exclude_paths=[]` (exclude wins; an empty
  include means "everywhere"), `use_default_scopes=True`, `force=False`.
- **`IngestDocument`** — `url`, `title=""`, `content`, `content_format="text"`.
- **`IngestRequest`** — `site=""` (derived from the first document's host when empty), `documents`.

## See also

- [[wiki/architecture/agent-graph]] — `run_chat` / `run_confirm` behind these endpoints
- [[wiki/architecture/state-and-results]] — the `to_dict` body these endpoints return
- [[wiki/security/sensitivity-model]] — `validate_config` fail-fast and the L2/L3 confirm flow
- [[wiki/security/guardrails]] — plan store, DSN-safe logging, `run_confirm` invariants
- [[wiki/widget/streaming-client]] — how the widget consumes the SSE stream
- [[wiki/ops/configuration]] — the env vars these settings come from
- [[overview]]
