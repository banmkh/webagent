---
type: widget
tags: [widget, streaming, contract]
updated: 2026-07-16
status: current
sources: ["widget/src/api.ts"]
---

# Fallback to Plain POST

`fallbackToChat` (`widget/src/api.ts:155`) calls `chat()` and routes its `result`/`error` through the same `onResult`/`onError` handlers, so the widget behaves **identically** whether streaming or falling back.

The **latch is session-scoped** and only set by a 404/405 — a backend that never implements `/v1/chat/stream` degrades gracefully to one-shot chat after the first request. A transient network error never latches.

See [[wiki/widget/streaming-client/chat-stream]] for where the latch is set, and [[wiki/widget/streaming-client/streaming-v1-rules]] for the client rule. Back to [[wiki/widget/streaming-client]].
