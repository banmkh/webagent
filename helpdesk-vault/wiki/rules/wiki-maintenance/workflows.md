---
type: rule
tags: [wiki, process, law, workflow]
updated: 2026-07-16
status: current
---

# Update / Query / Lint Workflows

**Update (every project change):** identify the touched pages (usually 1–4) → revise stale
claims, bump `updated:`, keep `sources:` true → contradictions get flagged inline
(`> ⚠️ Conflicts with <source>: …`), never silently flattened → prefer editing over
near-duplicates → refresh [[index]] → append one line to [[log]]:
`## [YYYY-MM-DD] update | <what> → touched: [[a]], [[b]]`.

**Query:** [[index]] → open the relevant hubs → follow only the child links you need → code for
gaps. Substantial answers get filed back as pages — explorations compound.

**Lint (periodic):** contradictions, superseded claims, orphan pages, missing cross-refs, broken
`[[wiki-links]]`, pages over the token budget. Log as
`## [YYYY-MM-DD] lint | findings: N | fixed: M`.

Back: [[wiki/rules/wiki-maintenance]]
