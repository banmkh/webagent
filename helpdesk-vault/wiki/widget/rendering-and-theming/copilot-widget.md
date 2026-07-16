---
type: widget
tags: [widget, rendering]
updated: 2026-07-16
status: current
sources: ["widget/src/CopilotWidget.tsx"]
---

# CopilotWidget

`CopilotWidget({ api, hostContext, accent?, position?, title? })` (`widget/src/CopilotWidget.tsx:25`) is the root component.

- `accentColor = safeColor(accent) || '#4f46e5'` — an invalid accent falls back to the default indigo.
- `headerTitle` defaults to `'Co-pilot'`.
- `lastTurnIndex` marks the single **live** turn; only the most recent turn hosts an interactive confirm/verify control.
- An effect sets `--copilot-accent` via `element.style.setProperty` (`:42`).
- On unmount, any in-flight stream is aborted (`:48`).

**Handlers:**

- `handleSend` (`:59`) — guards empty input and the `pending` state, aborts the prior `AbortController`, then calls `api.chatStream` with the dispatch handlers. See [[wiki/widget/streaming-client]].
- `handleConfirm` (`:81`) / `handleVerify` (`:88`) — dispatch `confirmSent` then call `api.confirm`.
- `handleCancel` (`:95`) — dispatches `cancel`.

**Layout / a11y:** the toggle button sits at `z-index: 2147483000`; the panel is `340px` wide, `maxHeight 480`, inline-styled. `ProgressDots` uses `aria-live="polite"` (`:21`); the error banner uses `role="alert"`. The textarea and Send button are disabled while `pending`.

Back to [[wiki/widget/rendering-and-theming]].
