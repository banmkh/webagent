---
type: widget
tags: [widget, streaming, sse, contract]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/contracts/streaming-v1.md"]
---

# The streaming-v1 Contract

`helpdesk-vault/contracts/streaming-v1.md` is the **pinned** raw-layer source of truth for this handshake — by project rule the contract merges to `main` before either the widget or backend implements against it (see [[wiki/history/slices]] decision log). The wiki summarizes it; the contract file is authoritative.

**Transport.** `POST /v1/chat/stream`; request body, auth, and `X-Correlation-ID` are identical to `/v1/chat`. Response is `text/event-stream` with explicit `event:` names and single-line JSON `data:` payloads.

**Event types:**

- `token` — `{"text": "<delta>"}`, zero or more. Only the L1 `answered` path emits tokens.
- `result` — the full `AgentResult`, byte-identical to `/v1/chat`. Terminal, exactly one, always last.
- `error` — `{"error": {code, message}, "correlation_id": …}`. Terminal; replaces `result`.

Server + client rules: [[wiki/widget/streaming-client/streaming-v1-rules]]. Back to [[wiki/widget/streaming-client]].
