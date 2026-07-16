---
type: widget
tags: [widget, state-machine, contract]
updated: 2026-07-16
status: current
sources: ["widget/src/reducer.ts"]
---

# Reducer: Two Load-Bearing Rules

The two invariants of the [[wiki/widget/streaming-client/reducer]]:

- **Receive is authoritative.** `receive` overwrites the streamed tokens with the final result. This is deliberate: the backend's post-answer critic may regenerate or abstain *after* tokens were already streamed, so the assembled token text must never be trusted as the final answer. See [[wiki/concepts/abstain-and-critic]].
- **Error drops the partial stream, cancel preserves history.** On `error` the half-streamed turn is discarded (no misleading partial answer left on screen). On `cancel` the accumulated history is kept and a cancelled marker is appended — this is how a live L2/L3 confirm/verify prompt gets resolved without losing the conversation.

Back to [[wiki/widget/streaming-client]].
