---
type: widget
tags: [widget, streaming, sse, contract]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/contracts/streaming-v1.md"]
---

# streaming-v1: Server & Client Rules

Rules of the [[wiki/widget/streaming-client/streaming-v1-contract]].

**Server rules:**

1. **v1 answer-chunking amendment.** The reference backend's LLM client is *non-streaming*, and the critic must finish before an answer is authoritative. So the graph runs to completion and the final answer is *chunked* into `token` events that re-concatenate verbatim. This is transparent to the client — a future backend with a true streaming LLM can emit live tokens with **no client change**. Action-intent results (confirm/verify/execute) emit no tokens.
2. The critic runs on the complete text; the `result` carries the post-critic outcome.
3. Any mid-stream exception must emit an `error` event and close — the stream is never left without a terminal event.

**Client rules:** render `token` deltas live; treat `result` as authoritative and discard the assembled tokens; the confirm flow stays plain JSON; a 404/405 latches the fallback for the session, so the widget must work against a backend that lacks the endpoint.

Back to [[wiki/widget/streaming-client]].
