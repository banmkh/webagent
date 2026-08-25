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
- **NeedsConfirmation** — `action_name` plus a labeled per-arg list (`PlanArgList`), with Confirm/**Edit**/Cancel buttons; Confirm fires `onConfirm(plan.plan_id)`. Edit (slice D, 2026-08-25) opens `ArgEditor`: a prefilled form over the server-declared `plan.editable_args` (required fields starred and gate Save; original numeric/boolean types preserved on submit) whose Save fires `onRevise(plan.plan_id, args)` → `POST /v1/revise/{plan_id}` → the returned card supersedes this one (old card renders inert, its plan consumed server-side). A refused edit keeps the form open and surfaces the refusal code in the error banner — the original plan is untouched server-side. NeedsVerification gets the same Edit button (revise needs no code; the replacement re-demands it).
- **NeedsVerification** (`:91`) — a `consequences` list, a code input, and Verify/Cancel buttons.
- **Executed** (`:120`) — renders each step's returned data; see [[wiki/widget/rendering-and-theming/executed-rendering]].
- **RefusedOrBlocked** (`:136`).
- **CancelledTurn** (`:140`).
- **StreamingAnswer** (`:148`) — re-lexes the accumulated text on each render.

See [[wiki/widget/rendering-and-theming/live-vs-non-live]] and [[wiki/widget/rendering-and-theming/citations]]. Back to [[wiki/widget/rendering-and-theming]].
