---
type: knowledge
tags: [crawler, fetch, upsert, ssrf, pgvector]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/fetcher.py", "src/copilot/crawl/extract.py", "src/copilot/crawl/crawler.py"]
---

# Fetch, upsert, and the sink

`HttpFetcher` (`fetcher.py:33`) uses `httpx.Client(follow_redirects=False)`. On **every** call it
**re-runs `assert_url_allowed`** (so a redirect or DNS change to an internal host can't slip
through), streams the body, stops at `MAX_RESPONSE_BYTES` (5 MB, `fetcher.py:18`) by truncating,
drains `>= 400` responses to empty text, and decodes with `errors="replace"`. See
[[wiki/security/ssrf-defense]].

**Upsert-by-hash:** `content_hash` (`extract.py:110`, SHA-256) is compared against the stored
document hash; an unchanged page is skipped. The `force` flag bypasses **only this hash check**.
Text is chunked with `chunk_markdown` ([[wiki/knowledge/rag-pipeline]]); an empty result still calls
`replace_document(..., [])` (removing stale chunks), else chunks are embedded and stored.

`PgCrawlSink` (`crawler.py:247`) lazily imports `db` and runs `ensure_schema` in its constructor.
`ensure_site` (`crawler.py:257`) does `INSERT ... ON CONFLICT (domain) DO UPDATE RETURNING id`.
`replace_document` (`crawler.py:282`) upserts the `document` row (`ON CONFLICT (site_id, url)`), then
**deletes all its chunks and re-inserts** them — wholesale replacement is the simplest correct
upsert. See [[wiki/knowledge/database]].

The `progress` callback (`crawler.py:115`) reports live counters but **swallows every exception**,
so a broken progress sink never fails a crawl.

Back to [[wiki/knowledge/crawler]].
