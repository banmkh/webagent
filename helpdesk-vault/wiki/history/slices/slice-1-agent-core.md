---
type: history
tags: [history, delivery, worktrees]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/slice-1-agent-core.md"]
---

# Slice 1 — Agent Core

### Slice 1 — agent core (`44a813b`)

The foundational agent: a compiled `StateGraph` singleton with a strict **plan ≠
dispatch** separation, a **server-authoritative** action registry, and a separate
atomic **single-use** confirm entry point. Introduced the 3-tier sensitivity model
(an `IntEnum` on each action). Shipped with 83 tests. Plan:
`helpdesk-vault/plans/slice-1-agent-core.md`. See [[wiki/architecture/agent-graph]]
and [[wiki/security/sensitivity-model]].

### Slice 1 (widget) → sess-a (merge `a9bcc22`)

The embeddable chat widget (`3547941`), then the true one-line `<script>` drop-in
embed (`810632f`). See [[wiki/widget/embedding]].

Part of [[wiki/history/slices]].
