# Plan: SSE streaming answers + widget theming (feature/sess-a3)

Status: in progress

Source: `TASK.md` (session brief) + `docs/contracts/streaming-v1.md` (pinned, source of truth for
the wire protocol). Boundary: `widget/**` + `docs/plans/**` only.

## Approach
Two independent slices inside `widget/**`.

**(1) Streaming.** `api.ts` gains `chatStream()` alongside the existing `chat()`/`confirm()`. It owns
the transport decision entirely — the widget component never knows whether a given turn streamed or
fell back; it just gets `onToken`/`onResult`/`onError` callbacks. A new `sse.ts` holds a pure,
independently-testable buffering parser (`createSSEParser()`) that reassembles `event:`/`data:` blocks
across chunk boundaries. `reducer.ts` gains an `assistant-streaming` turn variant: `streamToken`
appends deltas to it, `receive` **replaces** it in place (authoritative per contract client-rule 2)
instead of appending, `error` **drops** it (matches today's failed-request behavior of adding no
assistant turn at all).

**(2) Theming.** `data-accent`/`data-position`/`data-title` flow from the `<script>` tag (or
`Copilot.init()`) through `AutoConfig` → `MountCopilotOptions` → `CopilotWidgetProps`. `accent` is
validated by a new `color.ts` (`safeColor`, hex/named/rgb-hsl-function allowlist — same
reject-and-fall-back-to-default pattern as `url.ts`'s `safeHref`) and applied via
`element.style.setProperty('--copilot-accent', …)` on a wrapper ref, referenced as `var(--copilot-accent)`
in inline styles — never string-interpolated into a stylesheet. `position` collapses any non-`'left'`
value to `'right'`. `title` is plain JSX text (auto-escaped, same as everywhere else).

## Target files (widget/)
- `src/sse.ts` (new) — `createSSEParser()`: `push(chunk)`/`flush()` → `SSEMessage[]`.
- `src/api.ts` (edit) — `ApiClient.chatStream(message, hostContext, handlers, signal)`; `StreamHandlers`
  type; session-scoped `streamingUnsupported` flag (closure state in `createApiClient`); 404/405 →
  fallback to `chat()`; malformed per-message JSON skipped, not fatal; stream-closed-without-terminal
  → `onError`; abort → resolve silently, no handler calls. Exported `toApiError()` reused by
  `CopilotWidget`'s `runApiCall`.
- `src/reducer.ts` (edit) — `assistant-streaming` turn; `streamToken` action; `receive`/`error` handle
  the streaming-turn replace/drop cases; existing non-streaming paths unchanged (regression-tested).
- `src/messages.tsx` (edit) — `StreamingAnswer({text})` (thin `<Markdown>` wrapper, co-located with the
  other turn-role renderers).
- `src/color.ts` (new) — `safeColor(value): string | null`.
- `src/CopilotWidget.tsx` (edit) — `accent`/`position`/`title` props; `handleSend` calls `chatStream`
  with an `AbortController` (abort previous-in-flight on new send + on unmount); wrapper `ref` sets the
  `--copilot-accent` custom property; header row renders `title`; button/panel position uses `side`.
- `src/embed.ts` (edit) — `MountCopilotOptions` gains `accent?`/`position?`/`title?`, threaded to
  `CopilotWidget`.
- `src/auto-core.ts` (edit) — `AutoConfig` + `readConfigFromScript` read `data-accent`/`data-position`/
  `data-title`; `initFromConfig` forwards them to `mountCopilot`.
- `README.md` (edit) — streaming + theming sections, contract link.
- Tests: `__tests__/sse.test.ts` (new), `__tests__/api.test.ts` (extend), `__tests__/reducer.test.ts`
  (extend), `__tests__/CopilotWidget.test.tsx` (extend — fix existing mock to add `chatStream`), new
  `__tests__/theming.test.ts`.
- Untouched: `host-context.ts`, `markdown.tsx`, `url.ts`, `types.ts` (no wire-shape change — `result`
  streamed event is byte-identical `AgentResult`).

## Sequenced steps
1. `sse.ts` + tests (pure, no I/O).
2. `api.ts` `chatStream` + `toApiError` + tests (fetch/reader mocked, exercises the real parser).
3. `reducer.ts` streaming turn + tests.
4. `CopilotWidget.tsx` wiring (chatStream, abort, streamed-turn rendering) + `messages.tsx`
   `StreamingAnswer` + integration tests (incremental render, result-replaces-tokens, partial-markdown
   doesn't crash, abort-on-unmount). Fix the pre-existing cancel test's `ApiClient` mock.
5. `color.ts` + theming wiring (`embed.ts`, `auto-core.ts`, `CopilotWidget.tsx`) + tests (accent
   validated/applied via custom property, position left/right, title escaped, CSS-injection attempt
   rejected).
6. README; build; measure iife size delta (marked/preact unchanged, so expect it to stay near the
   sess-a2 baseline — flag if it doesn't); reviews.

## Test strategy (vitest jsdom)
- `sse.test.ts`: split-across-chunks event, multiple events in one chunk, CRLF line endings, no-data
  block ignored.
- `api.test.ts`: token+result happy path; error event; malformed data line skipped (stream continues);
  404 and 405 fallback (asserts the second `fetch` call hits `/v1/chat`); second `chatStream` call on
  the same client skips `/v1/chat/stream` entirely; abort → zero handler calls; stream closes with no
  terminal event → `onError`; non-2xx/non-404/405 initial response → error envelope parsed like `chat()`.
- `reducer.test.ts`: `streamToken` creates then accumulates an `assistant-streaming` turn; `receive`
  replaces it (turn count unchanged); `receive` with no streaming turn still appends (regression);
  `error` drops a live streaming turn; `error` with none is a no-op on `turns` (regression).
- `CopilotWidget.test.tsx`: tokens render incrementally; `result` replaces streamed text with the
  authoritative answer; malformed/incomplete markdown deltas render without throwing; unmounting mid-stream
  aborts the signal; existing cancel-flow test passes with an updated mock.
- `theming.test.ts`: valid hex/named accent applied as the custom property value; a CSS-breakout string
  (`red;} body{background:url(x)}`) is rejected, default accent used instead, and the literal payload
  never appears in any DOM attribute/text; `position=left` moves button/panel to the left, anything else
  defaults right; `title` renders as escaped text, defaults to "Co-pilot" when absent.

## Risks
- `marked.lexer` on truncated input: verified via manual check — never throws, falls back to plain text/
  literal tokens. No special-casing needed in `Markdown`/`StreamingAnswer`.
- jsdom's `Response`/`ReadableStream` in fetch mocks: tests construct a hand-rolled reader stub
  (`{read, cancel}`) rather than relying on jsdom's native fetch streaming support, matching how
  `api.test.ts` already hand-rolls `Response`-shaped objects instead of real `Response`.
- Backend endpoint doesn't exist yet — `chatStream`'s only integration point with reality is the 404/405
  fallback path, which is what a real deployment will hit today. Contract ambiguity, if any hit during
  implementation, gets flagged here rather than guessed at.

## Rollback
Each slice its own commit. Streaming and theming are independent (theming doesn't touch `api.ts`/`sse.ts`/
`reducer.ts`; streaming doesn't touch `color.ts`/`auto-core.ts`'s theming fields) — either can be reverted
without the other.

## Completion checklist
- [x] `sse.ts` parser + tests green (10 tests)
- [x] `api.ts` `chatStream` (fallback, malformed-data tolerance, abort, no-terminal-event handling) +
      tests (27 tests total in api.test.ts)
- [x] `reducer.ts` streaming-turn semantics (replace on result, drop on error) + tests, no regressions
      (14 tests)
- [x] `CopilotWidget.tsx` wired end-to-end; incremental render; result-authoritative; abort-on-unmount
      (5 dedicated streaming tests + existing cancel-flow test updated)
- [x] Theming: accent (validated, custom-property), position, title; CSS-injection test green
      (14 tests in theming.test.tsx + 2 in auto.test.ts)
- [x] All 112 tests green; build green; iife 70.21→74.34 kB raw (23.69→25.10 kB gzip, well under
      the ~100 kB target); README updated
- [x] Reviews: `docs/plans/sess-a3-streaming-theming-reviews/` — code_review.md PASS, security_review.md
      PASS (LOW notes only: `color.ts` NAMED regex accepts non-real color words but never reaches a
      stylesheet so no breakout vector; no dedicated "second send aborts first stream" test; malformed
      `result` event reports `invalid_response` only after stream close rather than immediately —
      all documented as acceptable, not defects)
