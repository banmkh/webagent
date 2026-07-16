---
type: rule
tags: [wiki, process, law]
updated: 2026-07-16
status: current
---

# Wiki Maintenance — Project Law

**TL;DR:** The wiki under `helpdesk-vault/` is the project backbone — a persistent, compounding
synthesis layer the LLM maintains (Karpathy llm-wiki pattern). **Any change to the project must
update the wiki in the same session/PR** — a change without its wiki sync is incomplete. Every
page is a token-budgeted hub (**≤ ~150 words / ~200 tokens body**); detail lives in linked child
pages under the same budget.

- [[wiki/rules/wiki-maintenance/layers-and-layout]] — raw sources vs wiki vs schema; vault tree; the `knowledge/` runtime-corpus gotcha
- [[wiki/rules/wiki-maintenance/page-conventions]] — frontmatter, the token-budget law, hub+children structure, link style
- [[wiki/rules/wiki-maintenance/workflows]] — update on every change; query via hubs; periodic lint

## See also

- [[index]] — the catalog · [[overview]] — end-to-end synthesis
- `CLAUDE.md` §9 — the schema pointer every session loads
