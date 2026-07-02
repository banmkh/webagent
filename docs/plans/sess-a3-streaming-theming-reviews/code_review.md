# Code Review

## Status
PASS

## Findings
- **LOW** `widget/src/color.ts:2` — `NAMED` regex (`^[a-zA-Z]{3,20}$`) accepts any 3-20 letter word, not just real CSS color keywords (e.g. `"banana"` passes). Not a security gap (value only ever reaches the DOM via `style.setProperty`, never string-interpolated into a stylesheet, so there's no breakout vector), but an invalid "color" silently no-ops in the browser instead of falling back to `DEFAULT_ACCENT` the way a rejected value does. Consider validating against a real CSS named-color list, or documenting the accepted behavior.
- **LOW** `widget/src/CopilotWidget.tsx:65` — `handleSend`'s abort-previous-in-flight-stream-before-new-send behavior (design point 4) is implemented correctly but has no dedicated test; only unmount-abort is covered in `CopilotWidget.test.tsx`. Not required by the plan's own test list, so not blocking, but worth a follow-up test given it's a concurrency-sensitive path.
- **LOW** `widget/src/api.ts:88-95` — a malformed `result` event (JSON parse failure) is silently skipped (`continue`) rather than triggering `onError` immediately; the stream then runs to completion and only reports `invalid_response` after `done`. Contract doesn't specify this case explicitly and plan text ("malformed per-message JSON skipped, not fatal") is general, so this is a reasonable, consistent interpretation — flagging only as a documentation/edge-case note, not a defect.

## Passing
- `sse.ts`'s `createSSEParser()` correctly buffers across `push()` calls, handles multi-event chunks, split boundaries, CRLF/CR normalization, and `flush()` for a final message without a trailing blank line — verified against the unit tests in `sse.test.ts`, all cases sound.
- `api.ts`'s `streamingUnsupported` flag is closure-scoped per `createApiClient()` call (`widget/src/api.ts:144`) — no module-level/shared state; concurrent `chatStream` calls on the same client can at worst redundantly set the same flag, never corrupt it. 404/405 fallback, malformed-message tolerance, stream-closed-without-terminal → `onError`, and abort → silent no-op are all implemented and match the contract and plan exactly (`widget/src/api.ts:177-218`).
- `reducer.ts`'s `assistant-streaming` turn variant is handled correctly in all four relevant actions (`streamToken` create/accumulate, `receive` replace-in-place, `error` drop); non-streaming regression paths (no streaming turn present) are unchanged and covered by dedicated regression tests (`reducer.test.ts:121-131,145-155`).
- `CopilotWidget.tsx` wires `chatStream` with an `AbortController`, aborts the previous controller before starting a new send (`widget/src/CopilotWidget.tsx:65-67`) and on unmount (`:48`); confirm/verify flow (`handleConfirm`/`handleVerify`) is untouched, still plain `api.confirm` JSON calls, matching contract rule 3.
- `color.ts`'s `safeColor` HEX/FUNCTIONAL regexes are correctly anchored (`^...$`) and character-whitelisted, closing off stylesheet-breakout attempts; applied via `style.setProperty` on a ref (`CopilotWidget.tsx:42-44`), never string-interpolated — confirmed by the CSS-injection test in `theming.test.tsx:55-63`.
- `position`/`title` theming props thread cleanly `auto-core.ts` → `embed.ts` → `CopilotWidget.tsx`; `title` renders as plain JSX text (auto-escaped, confirmed by `theming.test.tsx:91-97`); `position` collapses any non-`'left'` value to `'right'` as specified.
- Diff stays entirely within `widget/**` + `docs/plans/**`; no backend files touched, respecting the worktree boundary.
- 112/112 tests green, `npm run build` green (tsc -b + both vite configs), iife 70.21→74.34 kB raw / 23.69→25.10 kB gzip — all independently reproduced during this review.

## Notes for follow-up
- Consider tightening `NAMED` in `color.ts` to a real CSS color-keyword list if stricter validation (vs. silent no-op) matters later.
- Consider a regression test for "second send aborts the first in-flight stream" in `CopilotWidget.test.tsx`.
