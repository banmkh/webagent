---
type: widget
tags: [widget, rendering]
updated: 2026-07-16
status: current
sources: ["widget/src/messages.tsx"]
---

# Executed: Rendering Returned Data

**Executed** (`widget/src/messages.tsx:120`) renders each step's **returned data**, not just its status.

A successful step with a body goes through the host-agnostic `ResultData` renderer:

- a list payload — array or `{ items | data | results | games }` — becomes titled rows with an optional genre/price detail;
- an object becomes key/value lines;
- otherwise pretty JSON.

A success with no body (writes like `topup`) shows "Done."; a failed step shows its status code + error.

This is what makes read actions (`list_games`, `get_balance`, `list_owned`) usable — before, the caller saw only `action: ok`.

Back to [[wiki/widget/rendering-and-theming/per-status-rendering]] · [[wiki/widget/rendering-and-theming]].
