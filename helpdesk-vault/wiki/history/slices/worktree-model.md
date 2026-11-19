---
type: history
tags: [history, worktrees, delivery]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/PROGRESS_REPORT.md", "helpdesk-vault/plans/roadmap-future.md"]
---

# Worktree Model & Audience Artifact

Development runs in three parallel git worktrees:

- **A** = widget (`widget/**`)
- **B** = backend
- **manager** = glue and merges (integrates A and B, ships cross-cutting fixes)

Each slice's plan lives in `helpdesk-vault/plans/<slice>.md` with a sibling
`<slice>-reviews/` directory of reviewer reports — the append-only raw history
layer. `helpdesk-vault/plans/roadmap-future.md` is the living roadmap. Standing ops-debt: rotate the OpenRouter
key, make docker-compose a clean clone→run story, keep `helpdesk-vault/contracts/`
as the A↔B source of truth.

**Audience-facing artifact:** `helpdesk-vault/PROGRESS_REPORT.md` (untracked) is a
July-4 non-technical stakeholder status report — a narrative plus a mermaid
pipeline diagram and a "current challenges" section (static crawler misses JS/SPA
sites; UI-automation vs. dynamic interfaces; knowledge freshness). Not a wiki page,
but the stakeholder-facing view of the same delivery arc.

Part of [[wiki/history/slices]].
