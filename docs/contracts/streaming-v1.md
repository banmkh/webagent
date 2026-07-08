# Contract: streaming chat v1 (SSE)

Status: PINNED — both the widget client and the backend endpoint implement this
document. Changes require editing this file first, on `main`, before either side
implements the change.

## Endpoint

`POST /v1/chat/stream`

- Request body, auth (`Authorization: Bearer <service token>`), and
  `X-Correlation-ID` semantics are **identical to `POST /v1/chat`**.
- Response: `Content-Type: text/event-stream`.

## Events

Each SSE message has an explicit `event:` name and a single-line JSON `data:`.

| event | data | meaning |
|---|---|---|
| `token` | `{"text": "<delta>"}` | Append `text` to the in-progress answer. Zero or more. Only the L1 question path emits tokens; action/other intents may emit none. |
| `result` | The full final `AgentResult` JSON — **byte-for-byte the same shape `POST /v1/chat` returns** (including `plan.plan_id` for L2/L3). | Terminal. Exactly one per stream, always the last event. |
| `error` | `{"error": {"code": str, "message": str}, "correlation_id": str}` (same shape as the non-streaming error body) | Terminal, replaces `result` on failure. |

## Client rules

1. Render `token` deltas incrementally as the pending assistant message.
2. When `result` arrives it is **authoritative**: discard the assembled token
   text and render the `result` payload through the normal (non-streaming)
   render path. The two can legitimately differ — the critic loop may
   regenerate or abstain *after* tokens were streamed.
3. Confirmation flow is unchanged: L2/L3 `result`s carry `plan.plan_id`;
   `/v1/confirm/{plan_id}` stays plain JSON (never streamed).
4. **Fallback:** if the endpoint answers 404 or 405, mark streaming unsupported
   for the rest of the widget session and use `POST /v1/chat`. A widget built
   against this contract must work unmodified against a backend that has not
   shipped the endpoint yet.

## Server rules

1. Emit `token` deltas for the answered path, then exactly one authoritative
   `result`. **v1 note:** the reference backend's LLM client is non-streaming and
   the critic must complete before the answer is authoritative, so the graph runs
   to completion and the final answer is chunked into a few `token` events
   (re-concatenating to the answer verbatim) rather than streamed live from the
   LLM. This is client-transparent — deltas then an authoritative `result`, per
   client rules — and a future streaming LLM client may emit true live tokens
   without any client change. Action/other intents emit no `token` events.
2. Run the critic loop on the complete text as usual; the `result` event
   carries the post-critic outcome (which may be an abstain that contradicts
   the streamed tokens — that is expected, see client rule 2).
3. On any mid-stream exception emit `error` and close; never leave a stream
   open without a terminal event.
