---
type: knowledge
tags: [crawler, ingest, ssrf]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/crawler.py"]
---

# Crawl pipeline, end to end

`crawl_site` (`crawler.py:78`) runs a fixed pipeline — **discover → fetch → extract → gate →
chunk → embed → upsert**. Every gate is **drop-only** (never re-admits a dropped URL/page) and
every *post-fetch* gate **fails neutral** (an exception keeps the page). Order (`crawler.py:130`
onward):

1. **`assert_url_allowed(base_url)` FIRST** — before any discovery or fetch; a private/internal base
   URL is rejected up front. See [[wiki/security/ssrf-defense]].
2. `domain = netloc.lower()`; `sink.ensure_site(domain)` returns the site id.
3. Build a `UrlFilter`, run `discover_urls` — **Gate 1 runs inside discovery**, so filtered junk
   never counts against `max_pages`.
4. If `knowledge_gate` on, construct `KnowledgeClassifier` **once**; a constructor failure
   **disables** the gate (fail neutral) rather than aborting.
5. **Per URL:** fetch → skip non-200/non-HTML → extract → Gate 2b (quality) → Gate 2c (knowledge
   centroid) → upsert-by-hash → chunk → embed → `replace_document`.

`CrawlResult` (`crawler.py:30`) accumulates `pages_fetched`, `pages_skipped`, `chunks_indexed`,
`urls_filtered`, plus `errors[]` and `filtered[]`, serializing via `as_dict`.

Back to [[wiki/knowledge/crawler]].
