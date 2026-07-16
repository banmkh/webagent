---
type: widget
tags: [widget, streaming, sse]
updated: 2026-07-16
status: current
sources: ["widget/src/api.ts"]
---

# Consuming the Stream: chatStream

`chatStream` (`widget/src/api.ts:177`):

1. If the `streamingUnsupported` latch is set, short-circuit straight to `fallbackToChat`.
2. Otherwise POST `/v1/chat/stream` with the abort `signal`.
   - An `AbortError` is swallowed silently (the caller aborted deliberately).
   - Any other rejection becomes `network_error` and is reported — but does **not** latch (a transient network blip must not permanently disable streaming).
   - **404 or 405** → set `streamingUnsupported = true`, then `fallbackToChat`. This is the "backend doesn't have the endpoint" signal, and it latches for the session.
   - Any other non-ok status → parse the error envelope and deliver it via `onError`.
   - Missing response body → `invalid_response`.
3. On a good response, `consumeStream` (`:109`) drives the read loop.

See [[wiki/widget/streaming-client/consume-and-dispatch]] and [[wiki/widget/streaming-client/fallback]]. Back to [[wiki/widget/streaming-client]].
