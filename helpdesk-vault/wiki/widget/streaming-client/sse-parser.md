---
type: widget
tags: [widget, streaming, sse]
updated: 2026-07-16
status: current
sources: ["widget/src/sse.ts"]
---

# The SSE Parser

`createSSEParser()` (`widget/src/sse.ts:29`) is a pure, stateful function returning `{ push(chunk), flush() }`, each yielding an array of `SSEMessage { event, data }`. It is decoupled from the network so it can be unit-tested exhaustively.

**`push(chunk)`:**

1. Normalize newlines — convert `\r\n` and lone `\r` to `\n` (network chunks may split mid-frame or arrive with CRLF).
2. Append the normalized text to an internal buffer.
3. Extract every complete block terminated by a blank line (`\n\n`), parse each, return them.
4. Keep any trailing partial block for the next `push`.

**`flush()`** emits any trailing partial block still buffered when the stream ends.

**`parseBlock`** (`widget/src/sse.ts:6`): default event name is `"message"`; `event:` and `data:` prefixes are stripped and `trimStart`-ed; multiple `data:` lines join with `\n`; a block with **zero** `data:` lines parses to `null` (ignored); `id:`, `retry:`, and comment lines are ignored.

Fed by [[wiki/widget/streaming-client/consume-and-dispatch]]. Back to [[wiki/widget/streaming-client]].
