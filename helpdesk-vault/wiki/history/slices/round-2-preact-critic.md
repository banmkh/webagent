---
type: history
tags: [history, delivery, worktrees]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/sess-a2-preact-markdown.md", "helpdesk-vault/plans/sess-b2-eval-critic.md"]
---

# Round 2 — Preact/Markdown + Critic Loop

### Round 2 — Preact/markdown (merge `048e874`) + critic loop (merge `25e6f5b`)

- **sess-a2** — React→`preact/compat` aliasing (a build-only swap, `cefc5cf`), the
  token-walking markdown renderer, citation dedupe, and a zero raw-HTML surface
  (`2027f55`). Plan: `helpdesk-vault/plans/sess-a2-preact-markdown.md`. See
  [[wiki/widget/rendering-and-theming]].
- **sess-b2** — the `evaluate` critic and `manager` nodes forming a bounded
  generate→evaluate→manager cycle, plus the `EVAL_*` config and per-role model
  selection (`a6b1268`, `9bf58ee`). Grew 107→144 tests and fixed a **critical**
  non-dict critic-JSON crash. Plan:
  `helpdesk-vault/plans/sess-b2-eval-critic.md`. See
  [[wiki/concepts/abstain-and-critic]] and [[wiki/llm/provider-and-models]].

Part of [[wiki/history/slices]].
