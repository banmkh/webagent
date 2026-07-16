---
type: widget
tags: [widget, streaming, sse, state-machine, contract]
updated: 2026-07-16
status: current
sources: ["widget/src/api.ts", "widget/src/sse.ts", "widget/src/reducer.ts", "widget/src/types.ts", "helpdesk-vault/contracts/streaming-v1.md"]
---

# Streaming Client

**TL;DR:** The widget's `ApiClient` streams answers over SSE and falls back to plain POST when the endpoint is missing. A pure SSE parser reassembles blocks across chunks; a reducer drives the UI where the final `result` always overrides streamed tokens. Handshake pinned in `contracts/streaming-v1.md`.

## Pages

- [[wiki/widget/streaming-client/api-client]] — three-method interface + request plumbing.
- [[wiki/widget/streaming-client/sse-parser]] — `createSSEParser`, chunk-safe.
- [[wiki/widget/streaming-client/chat-stream]] — `chatStream` flow: latch, 404/405, abort.
- [[wiki/widget/streaming-client/consume-and-dispatch]] — read loop + message routing.
- [[wiki/widget/streaming-client/fallback]] — `fallbackToChat` + session-scoped latch.
- [[wiki/widget/streaming-client/agent-result]] — the `AgentResult` union + types.
- [[wiki/widget/streaming-client/reducer]] — `Turn`/`State` and the seven actions.
- [[wiki/widget/streaming-client/reducer-invariants]] — receive-authoritative; error/cancel.
- [[wiki/widget/streaming-client/streaming-v1-contract]] — transport + event types.
- [[wiki/widget/streaming-client/streaming-v1-rules]] — server chunking + client rules.

## See also

- [[wiki/widget/rendering-and-theming]] — how each `AgentResult` status is rendered
- [[wiki/widget/embedding]] — how the `ApiClient` is created and mounted
- [[wiki/architecture/http-api]] · [[wiki/architecture/state-and-results]] · [[wiki/concepts/abstain-and-critic]] · [[wiki/llm/failure-modes]]
- [[overview]]
