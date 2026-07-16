---
type: knowledge
tags: [crawler, dashboard, cli]
updated: 2026-07-16
status: current
sources: ["src/copilot/dashboard.py", "src/copilot/crawl/__main__.py"]
---

# Live tracking, the /dashboard, and CLI

Every invocation writes one `crawl_run` row (`kind`, `status`, counters), **updated live during the
run** so the dashboard watches them climb. The self-contained `DASHBOARD_HTML` page
(`src/copilot/dashboard.py`) is served at `/dashboard`: vanilla JS, no build step, no external assets
(CSP-friendly, same-origin). It holds an admin Bearer token in `localStorage['copilot_admin_token']`
(dev convenience) and sends it on every request; all data endpoints are admin-gated server-side, and
a 401 surfaces a token banner. It renders a KPI row, a crawl-start form (`POST /v1/admin/crawl`) with
a live runs table, a crawled-sites list, a documents table with a per-chunk modal, and a
recent-actions/plans audit panel. Polls every 2.5 s.

`python -m copilot.crawl <base_url>` (`crawl/__main__.py:19`) is a local-operator entry with **no
auth gate** (the token-gated equivalent is `POST /v1/admin/crawl`). It requires `DATABASE_URL` and
the `postgres` + `crawl` + `embeddings` extras, wires up `HttpFetcher` + `PgCrawlSink` +
`FastEmbedEmbedder`, applies the knowledge-gate config, closes the fetcher in a `finally`, and prints
`CrawlResult.as_dict` as JSON.

Back to [[wiki/knowledge/crawler]].
