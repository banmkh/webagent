---
type: widget
tags: [widget, streaming, sse]
updated: 2026-07-16
status: current
sources: ["widget/src/api.ts"]
---

# consumeStream & dispatchMessages

`consumeStream` (`widget/src/api.ts:109`): gets `body.getReader()`, decodes with a streaming `TextDecoder`, feeds each chunk into the SSE parser, and checks `signal.aborted` before every read. On `done` it calls the parser's `flush()`, and it cancels the reader early once a terminal event has been dispatched. A non-abort read error becomes `network_error` "Lost connection to co-pilot". If the stream ends without a terminal event, it raises `invalid_response` "Stream ended without a result".

`dispatchMessages` (`widget/src/api.ts:81`) routes each parsed SSE message:

- `token` → `{ text }` → `onToken`
- `result` → `AgentResult` → `onResult` (**terminal**)
- `error` → envelope → `onError` (**terminal**)
- unknown event names → ignored
- malformed JSON payload → skipped

`StreamHandlers` (`widget/src/api.ts:9`) is `{ onToken, onResult, onError }`.

Feeds the [[wiki/widget/streaming-client/sse-parser]]. Back to [[wiki/widget/streaming-client]].
