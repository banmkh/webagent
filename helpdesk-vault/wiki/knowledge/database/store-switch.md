---
type: knowledge
tags: [postgres, config, plan-store]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py"]
---

# The store switch

`DATABASE_URL` is the single switch:

- **Empty** → in-memory backends (numpy `KnowledgeStore` for retrieval, an in-process dict for the
  plan store).
- **Set** → Postgres backends (`PgKnowledgeIndex`, `PgCrawlSink`, and the Postgres plan store).

The same env var flips retrieval and the plan store together — see [[wiki/knowledge/rag-pipeline]]
and [[wiki/security/guardrails]].

Back to [[wiki/knowledge/database]].
