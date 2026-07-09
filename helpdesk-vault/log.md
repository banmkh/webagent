# Wiki Log

Append-only record of ingests / updates / queries / lints. Newest last.

## [2026-07-09] ingest | Initial wiki build — full codebase synthesis → new: all 21 wiki pages, [[overview]], [[index]]
Built from four parallel code-exploration passes (core, knowledge+crawl, widget+contract, ops+tests+history) at commit d724a19 (+ uncommitted round-5 llm.py retry work, documented as such). Schema: CLAUDE.md §9 + [[wiki/rules/wiki-maintenance]].

## [2026-07-09] lint | initial link check: 340 links, 1 fixed
Vault relocated mid-session from `docs/` to `helpdesk-vault/` (now the Obsidian root); [[index]], [[overview]], [[log]] written at the new root. Fixed `[[../index]]` → `[[index]]` in [[wiki/rules/wiki-maintenance]]. (`[[a]]`/`[[b]]` in that page are placeholder examples in a code snippet, not links.)

## [2026-07-09] update | Vault move docs/ → helpdesk-vault/ propagated to code + schema → touched: [[wiki/rules/wiki-maintenance]], [[wiki/ops/docker-and-ci]], [[wiki/ops/configuration]], [[wiki/knowledge/rag-pipeline]], [[wiki/widget/streaming-client]], [[wiki/history/slices]]
User relocated the vault; synced the hard path dependencies: `Dockerfile` COPY, `config.py` KNOWLEDGE_DIR default, `.env.example`, CLAUDE.md §9, `.claude/` agent glue, and all stale `docs/` references in wiki pages. Recorded the vault↔runtime coupling (knowledge/ is the seed KB corpus) as a ⚠️ in [[wiki/rules/wiki-maintenance]].
