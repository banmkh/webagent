---
type: widget
tags: [widget, state-machine]
updated: 2026-07-16
status: current
sources: ["widget/src/reducer.ts"]
---

# The Reducer State Machine

`reducer.ts` drives the conversation UI. A `Turn` (`widget/src/reducer.ts:3`) is one of: `user { text }`, `assistant { result }`, `assistant-streaming { text }`, or `assistant-cancelled`. `State` (`:9`) is `{ turns, status: idle | pending | error, error? }`.

The seven actions (`:15`) and their transitions (`:30`):

| Action | Effect |
|--------|--------|
| `send` | append a `user` turn, status → `pending`, clear any error |
| `streamToken` | replace the last `assistant-streaming` turn with concatenated text, or append a new one |
| `receive` | **authoritative** — replace the trailing streaming turn *in place* with the final `assistant` result, status → `idle` |
| `confirmSent` | status → `pending`, turns unchanged |
| `error` | drop the trailing streaming turn, status → `error` |
| `cancel` | append an `assistant-cancelled` turn, status → `idle` |
| `reset` | back to `initialState` |

`initialState` at `:24`; the default branch calls `assertNever`.

Two load-bearing rules: [[wiki/widget/streaming-client/reducer-invariants]]. Back to [[wiki/widget/streaming-client]].
