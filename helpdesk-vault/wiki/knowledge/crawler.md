---
type: knowledge
tags: [crawler, ingest, ssrf, gates, sitemap, dashboard, pgvector]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/crawler.py", "src/copilot/crawl/discovery.py", "src/copilot/crawl/urlfilter.py", "src/copilot/crawl/extract.py", "src/copilot/crawl/knowledge_score.py", "src/copilot/crawl/fetcher.py", "src/copilot/crawl/__main__.py", "src/copilot/ingest.py", "src/copilot/dashboard.py"]
---

# Crawler — discover, gate, chunk, embed, upsert

**TL;DR:** The crawler turns a public docs/help site into knowledge-base chunks through a fixed
pipeline — **discover → fetch → extract → gate → chunk → embed → upsert** — guarded at three points
so junk (catalog, cart, login) never reaches the corpus. Every gate is **drop-only**; every
post-fetch gate **fails neutral**. A separate `ingest.py` path lets a trusted host POST page text
directly (**no gates**). Entry point `crawl_site` (`crawler.py:78`); SSRF defense wraps it — see
[[wiki/security/ssrf-defense]].

## Pages

- [[wiki/knowledge/crawler/pipeline]] — `crawl_site` order, drop-only/fail-neutral, `CrawlResult`
- [[wiki/knowledge/crawler/discovery]] — robots → same-domain sitemaps → BFS
- [[wiki/knowledge/crawler/gate-url-lexicon]] — Gate 1: URL scopes + template collapse
- [[wiki/knowledge/crawler/gate-quality]] — Gate 2b: thin-content / nav-shell drop
- [[wiki/knowledge/crawler/gate-knowledge-centroid]] — Gate 2c: zero-API embedding classifier
- [[wiki/knowledge/crawler/fetch-upsert-sink]] — `HttpFetcher`, upsert-by-hash, `PgCrawlSink`
- [[wiki/knowledge/crawler/direct-ingest]] — the gate-free `ingest_documents` path
- [[wiki/knowledge/crawler/dashboard-cli]] — `crawl_run` tracking, `/dashboard`, the CLI

## See also

- [[wiki/security/ssrf-defense]] · [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/database]] · [[wiki/ops/configuration]] · [[overview]]
