---
type: widget
tags: [widget, rendering]
updated: 2026-07-16
status: current
sources: ["widget/src/messages.tsx"]
---

# Per-status Rendering

`AgentResultView` (`widget/src/messages.tsx:163`) switches on `status`:

- **Answered** (`messages.tsx:37`) — renders the answer through `Markdown`, then `dedupeCitations` → a `CitationLink` list.
- **NeedsClarification** (`:55`) — the `question` in a `pre-wrap` block.
- **NeedsConfirmation** (`:66`) — `action_name` plus `JSON.stringify(action_args)`, with Confirm/Cancel buttons; Confirm fires `onConfirm(plan.plan_id)`.
- **NeedsVerification** (`:91`) — a `consequences` list, a code input, and Verify/Cancel buttons.
- **Executed** (`:120`) — renders each step's returned data; see [[wiki/widget/rendering-and-theming/executed-rendering]].
- **RefusedOrBlocked** (`:136`).
- **CancelledTurn** (`:140`).
- **StreamingAnswer** (`:148`) — re-lexes the accumulated text on each render.

See [[wiki/widget/rendering-and-theming/live-vs-non-live]] and [[wiki/widget/rendering-and-theming/citations]]. Back to [[wiki/widget/rendering-and-theming]].
