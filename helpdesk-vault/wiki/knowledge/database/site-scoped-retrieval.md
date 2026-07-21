---
type: knowledge
tags: [database, pgvector, retrieval, multi-tenant, incident]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/pg_index.py", "src/copilot/config.py"]
---

# Site-Scoped Retrieval (KB_SITE_DOMAIN)

**Why (incident 2026-07-16):** a shared DB accumulates every site ever crawled. Leftover
`docs.cdp.coinbase.com` pages (249 docs from the July-9 demo) out-voted the steam-clone
help corpus (10 docs) — "What is the platform?" answered with **AgentKit**. The
`document.site_id` column existed for scoping but retrieval never filtered on it.

**Fix:** `KB_SITE_DOMAIN` pins `PgKnowledgeIndex` to one site — the SQL joins `site` and
adds `WHERE s.domain = %s`. Empty = unscoped (single-site DBs, dev). The stale CDP site
row was deleted (CASCADE cleared its documents/chunks).

- Test: `test_site_domain_scoping_excludes_foreign_corpus` (pg integration — run against a
  THROWAWAY pgvector; the fixture TRUNCATEs the corpus).
- Golden case `platform_identity`: answer must never contain "AgentKit".

Back: [[wiki/knowledge/database]] · [[wiki/ops/configuration]]
