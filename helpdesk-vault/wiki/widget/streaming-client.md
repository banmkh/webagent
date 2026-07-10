---
type: widget
tags: [widget, streaming, sse, state-machine, contract]
updated: 2026-07-09
status: current
sources: ["widget/src/api.ts", "widget/src/sse.ts", "widget/src/reducer.ts", "widget/src/types.ts", "helpdesk-vault/contracts/streaming-v1.md"]
---

# Streaming Client

**TL;DR:** The widget's `ApiClient` talks to three backend endpoints, streams answers over Server-Sent Events, and falls back to a plain POST when the streaming endpoint is missing. A small pure SSE parser reassembles event blocks across network chunks; a reducer drives the UI state machine where the final `result` is always authoritative over any tokens streamed before it. The whole client/server handshake is pinned in `helpdesk-vault/contracts/streaming-v1.md`.

## The ApiClient

`interface ApiClient` (`widget/src/api.ts:15`) exposes three methods:

- `chat(message, hostContext)` — POST `/v1/chat`, one-shot JSON (`widget/src/api.ts:146`).
- `confirm(planId, hostContext, code?)` — POST `/v1/confirm/{encodeURIComponent(planId)}` (`widget/src/api.ts:166`). This carries the L2/L3 confirmation or verification code and is **always plain JSON**, never streamed.
- `chatStream(message, hostContext, handlers, signal)` — POST `/v1/chat/stream`, SSE (`widget/src/api.ts:177`).

`createApiClient(fetchImpl, config)` (`widget/src/api.ts:141`) returns a closure holding the request headers and a **mutable `streamingUnsupported` latch** (see fallback below). Injecting `fetchImpl` is what makes the client testable.

### Request plumbing

- `buildHeaders` (`widget/src/api.ts:45`) sets `Content-Type: application/json` and adds `Authorization: Bearer <token>` **only if a token is configured**.
- `doFetch` (`widget/src/api.ts:70`) wraps the fetch call; any network-level rejection becomes an `ApiClientError` with code `network_error`.
- `parseResponse` (`widget/src/api.ts:53`) reads responses: on 2xx it parses JSON (a malformed body yields code `invalid_response`); on non-2xx it expects the standard envelope `{ error: { code, message }, correlation_id }` and raises an `ApiClientError`, falling back to `http_<status>` if the body isn't a recognizable envelope.

The error envelope shape is shared with the backend — see [[wiki/architecture/http-api]].

## The SSE parser

`createSSEParser()` (`widget/src/sse.ts:29`) is a pure, stateful function returning `{ push(chunk), flush() }`, each yielding an array of `SSEMessage { event, data }`. It is decoupled from the network so it can be unit-tested exhaustively.

**`push(chunk)` algorithm:**

1. Normalize newlines — convert `\r\n` and lone `\r` to `\n`. SSE frames are newline-delimited and network chunks may split mid-frame or arrive with CRLF.
2. Append the normalized text to an internal buffer.
3. Extract every complete block terminated by a blank line (`\n\n`), parse each, and return them.
4. Keep any trailing partial block in the buffer for the next `push`.

**`flush()`** emits any trailing partial block still buffered when the stream ends.

**`parseBlock`** (`widget/src/sse.ts:6`): default event name is `"message"`; `event:` and `data:` prefixes are stripped and `trimStart`-ed; multiple `data:` lines in one block are joined with `\n`; a block with **zero** `data:` lines parses to `null` (ignored); `id:`, `retry:`, and comment lines are ignored.

## Consuming the stream

`chatStream` (`widget/src/api.ts:177`) does:

1. If the `streamingUnsupported` latch is set, short-circuit straight to `fallbackToChat`.
2. Otherwise POST `/v1/chat/stream` with the abort `signal`.
   - An `AbortError` is swallowed silently (the caller aborted deliberately).
   - Any other rejection becomes `network_error` and is reported — but does **not** latch (a transient network blip must not permanently disable streaming).
   - **404 or 405** → set `streamingUnsupported = true`, then `fallbackToChat`. This is the "backend doesn't have the endpoint" signal, and it latches for the session.
   - Any other non-ok status → parse the error envelope and deliver it via `onError`.
   - Missing response body → `invalid_response`.
3. On a good response, `consumeStream` (`widget/src/api.ts:109`) drives the read loop.

`consumeStream`: gets `body.getReader()`, decodes with a streaming `TextDecoder`, feeds each chunk into the SSE parser, and checks `signal.aborted` before every read. On `done` it calls the parser's `flush()`, and it cancels the reader early once a terminal event has been dispatched. A non-abort read error becomes `network_error` with message "Lost connection to co-pilot". If the stream ends without a terminal event, it raises `invalid_response` "Stream ended without a result".

`dispatchMessages` (`widget/src/api.ts:81`) routes each parsed SSE message:

- `token` → `{ text }` → `onToken`
- `result` → `AgentResult` → `onResult` (**terminal**)
- `error` → envelope → `onError` (**terminal**)
- unknown event names → ignored
- a message whose JSON payload is malformed → skipped

`StreamHandlers` (`widget/src/api.ts:9`) is `{ onToken, onResult, onError }`.

### Fallback to plain POST

`fallbackToChat` (`widget/src/api.ts:155`) calls `chat()` and routes its `result`/`error` through the same `onResult`/`onError` handlers, so the widget behaves identically whether streaming or falling back. The **latch is session-scoped** and only set by a 404/405 — a backend that never implements `/v1/chat/stream` degrades gracefully to one-shot chat after the first request.

## The AgentResult union

`AgentResult` (`widget/src/types.ts:30`) is a discriminated union on `status`, and it is **byte-for-byte identical** whether it arrives from `/v1/chat` or as the streaming `result` event:

| `status` | Payload |
|----------|---------|
| `answered` | `answer`, `citations?` |
| `needs_clarification` | `question` |
| `needs_confirmation` | `plan` |
| `needs_verification` | `plan` |
| `executed` | `result.steps` |
| `refused` | `refusal_code` |
| `blocked` | `refusal_code` |

Supporting types: `HostContext` (`:1`), `Citation { source?, title?, url? }` (`:7`), `Plan { action_name, action_args, sensitivity, plan_id, consequences?, verification_required? }` (`:13`), `Step { action, status_code, ok, error?, result? }` (`:22`), `ApiError { code, message, correlationId? }` (`:39`), and `class ApiClientError extends Error` (`:45`). The server side of this union is described in [[wiki/architecture/state-and-results]].

## The reducer state machine

`reducer.ts` drives the conversation UI. A `Turn` (`widget/src/reducer.ts:3`) is one of: `user { text }`, `assistant { result }`, `assistant-streaming { text }`, or `assistant-cancelled`. `State` (`widget/src/reducer.ts:9`) is `{ turns, status: idle | pending | error, error? }`.

The seven actions (`widget/src/reducer.ts:15`) and their transitions (`widget/src/reducer.ts:30`):

| Action | Effect |
|--------|--------|
| `send` | append a `user` turn, status → `pending`, clear any error |
| `streamToken` | replace the last `assistant-streaming` turn with concatenated text, or append a new streaming turn if none exists |
| `receive` | **authoritative** — replace the trailing streaming turn *in place* with the final `assistant` result, status → `idle` |
| `confirmSent` | status → `pending`, turns unchanged |
| `error` | drop the trailing streaming turn, status → `error` |
| `cancel` | append an `assistant-cancelled` turn, status → `idle` |
| `reset` | back to `initialState` |

`initialState` at `widget/src/reducer.ts:24`; the default branch calls `assertNever`.

### Two load-bearing rules

- **Receive is authoritative.** `receive` overwrites the streamed tokens with the final result. This is deliberate: the backend's post-answer critic may regenerate or abstain *after* tokens were already streamed, so the assembled token text must never be trusted as the final answer. See [[wiki/concepts/abstain-and-critic]].
- **Error drops the partial stream, cancel preserves history.** On `error` the half-streamed turn is discarded (no misleading partial answer left on screen). On `cancel` the accumulated history is kept and a cancelled marker is appended — this is how a live L2/L3 confirm/verify prompt gets resolved without losing the conversation.

## Chat persistence (cookie)

The reducer state is in-memory, so a page reload would lose the conversation. `widget/src/chat-store.ts` persists it to a first-party cookie (`__copilot_chat__`, base64-encoded JSON, `SameSite=Lax` + `Secure` on https, 24h TTL, a hard ~3.5KB cap with newest-turns-kept truncation), keyed by `session_ref` so a new backend session starts fresh. `CopilotWidget` rehydrates via a lazy `useReducer` initializer (status **forced to idle** so a reload mid-stream can't restore a stuck spinner) and writes on settle-to-idle; the `reset` path (empty + idle) clears the cookie. Only durable `user`/`assistant` turns are stored — transient `assistant-streaming`/`assistant-cancelled` turns and any **trailing** `needs_confirmation`/`needs_verification` prompt are dropped, so a rehydrated actionable prompt can never re-render a live Confirm/Verify button against a plan the backend has already expired. Rehydrated turns are treated as **untrusted** (the cookie is user-writable) and flow through the same markdown/citation allowlists as any other turn — no new render path. Design caveat (5-agent review): because the widget runs on the host origin, the cookie rides the host's own same-origin requests (chat as PII in their logs) and never reaches the cross-origin copilot API — `localStorage` is the ergonomic fit and a swap is confined to the three `readRaw`/`writeRaw`/`removeRaw` primitives.

## The streaming-v1 contract

`helpdesk-vault/contracts/streaming-v1.md` is the **pinned** raw-layer source of truth for this handshake — by project rule the contract merges to `main` before either the widget or backend implements against it (see [[wiki/history/slices]] decision log). The wiki summarizes it; the contract file is authoritative.

**Transport.** `POST /v1/chat/stream`; request body, auth, and `X-Correlation-ID` are identical to `/v1/chat`. Response is `text/event-stream` with explicit `event:` names and single-line JSON `data:` payloads.

**Event types:**

- `token` — `{"text": "<delta>"}`, zero or more. Only the L1 `answered` path emits tokens.
- `result` — the full `AgentResult`, byte-identical to `/v1/chat`. Terminal, exactly one, always last.
- `error` — `{"error": {code, message}, "correlation_id": …}`. Terminal; replaces `result`.

**Server rules:**

1. **v1 answer-chunking amendment.** The reference backend's LLM client is *non-streaming*, and the critic must finish before an answer is authoritative. So the graph runs to completion and the final answer is *chunked* into `token` events that re-concatenate verbatim. This is transparent to the client — a future backend with a true streaming LLM can emit live tokens with **no client change**. Action-intent results (confirm/verify/execute) emit no tokens.
2. The critic runs on the complete text; the `result` carries the post-critic outcome.
3. Any mid-stream exception must emit an `error` event and close — the stream is never left without a terminal event.

**Client rules:** render `token` deltas live; treat `result` as authoritative and discard the assembled tokens; the confirm flow stays plain JSON; a 404/405 latches the fallback for the session, so the widget must work against a backend that lacks the endpoint.

## See also

- [[wiki/widget/rendering-and-theming]] — how each `AgentResult` status is rendered
- [[wiki/widget/embedding]] — how the `ApiClient` is created and mounted
- [[wiki/architecture/http-api]] — the server endpoints and error envelope
- [[wiki/architecture/state-and-results]] — the server-side `AgentResult` union
- [[wiki/concepts/abstain-and-critic]] — why `result` overrides streamed tokens
- [[wiki/llm/failure-modes]] — the backend behavior behind `error` events
- [[overview]]
