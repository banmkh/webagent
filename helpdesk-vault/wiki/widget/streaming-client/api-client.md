---
type: widget
tags: [widget, streaming, contract]
updated: 2026-07-16
status: current
sources: ["widget/src/api.ts"]
---

# The ApiClient

`interface ApiClient` (`widget/src/api.ts:15`) exposes three methods:

- `chat(message, hostContext)` — POST `/v1/chat`, one-shot JSON (`:146`).
- `confirm(planId, hostContext, code?)` — POST `/v1/confirm/{encodeURIComponent(planId)}` (`:166`). Carries the L2/L3 confirmation or verification code; **always plain JSON**, never streamed.
- `chatStream(message, hostContext, handlers, signal)` — POST `/v1/chat/stream`, SSE (`:177`).

`createApiClient(fetchImpl, config)` (`:141`) returns a closure holding the request headers and a **mutable `streamingUnsupported` latch**. Injecting `fetchImpl` makes the client testable.

**Request plumbing:**

- `buildHeaders` (`:45`) sets `Content-Type: application/json`, adding `Authorization: Bearer <token>` **only if a token is configured**.
- `doFetch` (`:70`) wraps fetch; any network-level rejection becomes an `ApiClientError` with code `network_error`.
- `parseResponse` (`:53`) — on 2xx parses JSON (malformed → `invalid_response`); on non-2xx expects `{ error: {code, message}, correlation_id }` and raises `ApiClientError`, falling back to `http_<status>`.

Envelope shape shared with the backend — see [[wiki/architecture/http-api]]. Back to [[wiki/widget/streaming-client]].
