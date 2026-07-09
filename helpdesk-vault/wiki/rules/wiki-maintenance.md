---
type: rule
tags: [wiki, process, law]
updated: 2026-07-09
status: current
---

# Wiki Maintenance — Project Law

**TL;DR:** The wiki under `helpdesk-vault/` is the backbone of the co-pilot project — a
persistent, compounding synthesis layer the LLM maintains (Karpathy llm-wiki pattern). Any change
to the project must update the wiki in the same session/PR. A change without its wiki sync is
incomplete.

## The three layers

1. **Raw sources (immutable):** the code (`src/`, `widget/`, `tests/`), `helpdesk-vault/plans/`
   (architect plans + review reports, append-only history), `helpdesk-vault/contracts/` (pinned
   A↔B interfaces), `FUTURE.md` (roadmap). The wiki cites these; it never replaces them.
2. **The wiki (LLM-owned synthesis):** `helpdesk-vault/index.md`, `helpdesk-vault/overview.md`,
   `helpdesk-vault/log.md`, and `helpdesk-vault/wiki/<section>/<page>.md`. Humans read it; the
   LLM writes and maintains all of it.
3. **The schema:** `CLAUDE.md` §9 plus this page — how the wiki is structured and the workflows
   for keeping it current.

## Layout

```
helpdesk-vault/             ← Obsidian vault root
  index.md                  ← catalog of every wiki page — START HERE
  overview.md               ← end-to-end synthesis of the whole system
  log.md                    ← append-only log: updates / queries / lints
  wiki/
    architecture/           ← graph topology, state, HTTP API
    security/               ← sensitivity model, guardrails, SSRF
    knowledge/              ← RAG pipeline, crawler, database
    llm/                    ← provider, model routing, failure modes
    widget/                 ← embed, streaming client, rendering/theming
    concepts/               ← cross-cutting ideas (actions/adapters, abstain)
    ops/                    ← docker/CI, configuration, testing
    history/                ← slice-by-slice delivery record
    rules/                  ← project law (this page)
  contracts/                ← raw layer: pinned interface contracts
  plans/                    ← raw layer: per-slice plans + reviews
  knowledge/                ← raw layer: seed KB markdown (faq/shipping/returns)
```

⚠️ `helpdesk-vault/knowledge/` doubles as the **runtime seed KB corpus**: it is the
`KNOWLEDGE_DIR` default (`src/copilot/config.py`) and is `COPY`'d into the Docker image
(`Dockerfile`). Renaming or moving the vault requires syncing `Dockerfile`, `config.py`, and
`.env.example` — this bit the project once already (2026-07-09 `docs/` → `helpdesk-vault/` move).

## Page conventions

Every wiki page starts with YAML frontmatter:

```yaml
---
type: architecture | security | knowledge | llm | widget | concept | ops | history | rule
tags: [tag1, tag2]
updated: YYYY-MM-DD
status: current | stale | draft
sources: ["src/copilot/graph.py", "helpdesk-vault/plans/slice-1-agent-core.md"]
---
```

Body structure: **TL;DR** (1–3 sentences) → detail with wiki-links and `file.py:line` code
references → **See also** bulleted links. The Obsidian vault root is `helpdesk-vault/`, so always
link with the full vault-relative path: `[[wiki/architecture/agent-graph]]`,
`[[wiki/rules/wiki-maintenance]]`, `[[overview]]`, `[[index]]`.

## Update workflow (on every project change)

1. Identify which wiki pages the change touches (usually 1–4; a merged slice may touch 10+).
2. Update each page: revise stale claims, add new facts, bump `updated:`, keep `sources:` true.
3. If new evidence contradicts a page, flag it inline — `> ⚠️ Conflicts with <source>: …` — and
   reconcile explicitly. Never silently flatten a disagreement.
4. Prefer editing an existing page over creating a near-duplicate. New page only for a genuinely
   new topic; add it to the right section.
5. Refresh `helpdesk-vault/index.md` (new entries or changed one-liners).
6. Append one line to `helpdesk-vault/log.md`:
   `## [YYYY-MM-DD] update | <what> → touched: [[a]], [[b]]`.

## Query workflow

Read `helpdesk-vault/index.md` → open the 3–8 relevant pages → follow links → drop into code
only for gaps. Substantial answers (comparisons, analyses, new connections) get filed back as
wiki pages — explorations compound, they don't evaporate into chat history.

## Lint workflow (periodic)

Check for: contradictions between pages; claims superseded by merged code; orphan pages (no
inbound links); concepts mentioned without a page; missing cross-refs; broken `[[wiki-links]]`.
Append findings to `helpdesk-vault/log.md` as `## [YYYY-MM-DD] lint | findings: N | fixed: M`.

## See also

- [[index]] — the catalog
- [[overview]] — end-to-end synthesis
- `CLAUDE.md` §9 — the schema pointer every session loads
