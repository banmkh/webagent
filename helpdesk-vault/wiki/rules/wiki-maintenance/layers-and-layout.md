---
type: rule
tags: [wiki, process, law]
updated: 2026-07-16
status: current
---

# The Three Layers & Vault Layout

1. **Raw sources (immutable):** code (`src/`, `widget/`, `tests/`), `plans/` (append-only
   history), `contracts/` (pinned A↔B interfaces), `helpdesk-vault/plans/roadmap-future.md`. The wiki cites these; it never
   replaces them.
2. **The wiki (LLM-owned synthesis):** `index.md`, `overview.md`, `log.md`,
   `wiki/<section>/<page>.md` hubs + `wiki/<section>/<page>/<topic>.md` children.
3. **The schema:** `CLAUDE.md` §9 + [[wiki/rules/wiki-maintenance]].

Sections: `architecture/ security/ knowledge/ llm/ widget/ concepts/ ops/ history/ rules/`.

⚠️ `helpdesk-vault/knowledge/` doubles as the **runtime seed KB corpus**: it is the
`KNOWLEDGE_DIR` default (`src/copilot/config.py`) and is `COPY`'d into the Docker image.
Renaming/moving the vault requires syncing `Dockerfile`, `config.py`, `.env.example` — this bit
the project once (2026-07-09 `docs/` → vault move).

Back: [[wiki/rules/wiki-maintenance]]
