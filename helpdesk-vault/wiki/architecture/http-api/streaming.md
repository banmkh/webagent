---
type: architecture
tags: [http, sse, streaming, token-pieces, v1-deviation]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Streaming details — SSE and `_token_pieces`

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

← Back to [[wiki/architecture/http-api]]
