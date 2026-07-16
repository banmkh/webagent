---
type: history
tags: [history, delivery, worktrees]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/sess-a3-streaming-theming.md", "helpdesk-vault/plans/sess-b3-crawler-pgvector.md"]
---

# Round 3 — SSE Client + Crawler/pgvector

### Round 3 — SSE client (merge `7a0bd0f`) + crawler/pgvector (merge `3617bd3`)

- **sess-a3** — the widget SSE `chatStream` and the pure `createSSEParser`, with
  the 404/405 fallback latch, plus theming via `safeColor` and CSS custom
  properties (`912b916`). Plan:
  `helpdesk-vault/plans/sess-a3-streaming-theming.md`. See
  [[wiki/widget/streaming-client]].
- **sess-b3** — the crawler and Postgres/pgvector persistence (`a36ca62`), with
  `DATABASE_URL` as the single switch, a `PgKnowledgeIndex` (HNSW) and a
  `PgPlanStore` (atomic SQL claim), and a robots→sitemap→BFS crawl that is SSRF
  fail-closed, disables redirects, enforces size caps, and upserts by content
  hash. 150+ tests against a live pgvector. Plan:
  `helpdesk-vault/plans/sess-b3-crawler-pgvector.md`. See [[wiki/knowledge/crawler]],
  [[wiki/knowledge/database]], [[wiki/security/ssrf-defense]].

Part of [[wiki/history/slices]].
