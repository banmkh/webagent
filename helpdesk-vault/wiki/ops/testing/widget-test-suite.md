---
type: ops
tags: [ops, testing, vitest]
updated: 2026-07-16
status: current
sources: ["widget/src/__tests__", "widget/vite.config.ts"]
---

# Widget Test Suite (Vitest + @testing-library/preact)

The Vitest config lives in `widget/vite.config.ts` (jsdom environment). Tests live
in `widget/src/__tests__/`:

- `color.test.ts` — `safeColor` accept/reject cases.
- `theming.test.tsx` — accent CSS var, breakout fallback, position, title escaping.
- `auto.test.ts` — config reading, `init`, shadow-root creation, double-init guard, no-auto-send invariant, and that the token never reaches the DOM or console.
- `sse.test.ts` — SSE parser edge cases.
- `reducer.test.ts` — all reducer transitions.
- `host-context.test.ts` — anon-id generation and the localStorage fallback.
- `messages.test.tsx` — per-status `AgentResultView` rendering.
- `markdown.test.tsx` — the XSS suite plus a **static guard** that `innerHTML`/`dangerouslySetInnerHTML` never appear in source.
- `api.test.ts` — all `ApiClient` variants, fallback-latch semantics, and abort paths.
- `CopilotWidget.test.tsx` — cancel, streaming, and unmount-abort behavior.

These map onto [[wiki/widget/rendering-and-theming]] and [[wiki/widget/streaming-client]].

Part of [[wiki/ops/testing]].
