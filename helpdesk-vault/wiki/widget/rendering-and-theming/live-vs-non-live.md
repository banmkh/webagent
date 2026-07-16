---
type: widget
tags: [widget, rendering, security]
updated: 2026-07-16
status: current
sources: ["widget/src/messages.tsx"]
---

# Live vs. Non-live Prompts

Only the most recent turn is interactive. For an older `needs_confirmation` / `needs_verification` turn, `AgentResultView` renders a **non-interactive summary** ("Confirmation requested: …") instead of live buttons.

This prevents a stale plan from being confirmed after the conversation has moved on — a confirm must act on the current plan or not at all. It pairs with the reducer's `cancel` semantics in [[wiki/widget/streaming-client/reducer-invariants]] and the single-use plan guarantee in [[wiki/security/sensitivity-model]].

Back to [[wiki/widget/rendering-and-theming]].
