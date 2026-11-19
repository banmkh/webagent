---
type: history
tags: [history, roadmap, delivery]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/roadmap-future.md"]
---

# Round 5 — Queued

From `helpdesk-vault/plans/roadmap-future.md`, the next round:

- **LLM call resilience** — retry + reasoning-exclude + safe-shape logging (in
  progress; the uncommitted `src/copilot/llm.py` retry policy and
  `tests/test_llm_retry.py` — retry 429/5xx/malformed, do **not** retry 402). See
  [[wiki/llm/failure-modes]].
- **Classify capability-question fix** — "Can I X?" must classify as a *question*,
  not a failed action attempt.
- **Signed host identity → RBAC.**
- **LLM batched URL triage** during crawls.

Further backlog (Round 5+): scheduled crawls, three-tier chat history, structured
per-turn logging, rate limiting, an admin dashboard, multi-tenant hardening, a
UI-automation fallback, DOM grounding, provider evolution, and widget polish.

Part of [[wiki/history/slices]].
