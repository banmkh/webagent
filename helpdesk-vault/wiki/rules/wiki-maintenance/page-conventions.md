---
type: rule
tags: [wiki, process, law, token-budget]
updated: 2026-07-16
status: current
---

# Page Conventions & Token Budget

Frontmatter on every page:

```yaml
---
type: architecture | security | knowledge | llm | widget | concept | ops | history | rule
tags: [tag1, tag2]
updated: YYYY-MM-DD
status: current | stale | draft
sources: ["src/copilot/graph.py"]
---
```

**Token budget (law, 2026-07-16): every page body ≤ ~150 words (~200 tokens).** A page is a hub:
TL;DR (1–2 sentences) → bullet links to child pages (`wiki/<section>/<page>/<topic>.md`), each
with a one-line hook → optional `file.py:line` pointers. Children obey the same budget — split
again rather than grow. Splitting redistributes content, never deletes it; ⚠️ disagreement
callouts survive moves. Exempt: `log.md`, `contracts/`, `plans/`.

Always link with full vault-relative paths: `[[wiki/architecture/agent-graph]]`, `[[overview]]`.

Back: [[wiki/rules/wiki-maintenance]]
