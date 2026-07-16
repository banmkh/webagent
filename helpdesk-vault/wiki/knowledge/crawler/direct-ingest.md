---
type: knowledge
tags: [crawler, ingest]
updated: 2026-07-16
status: current
sources: ["src/copilot/ingest.py"]
---

# The direct-ingest path (no gates)

`ingest_documents(domain, documents, *, sink, embedder, progress=None)` (`src/copilot/ingest.py:23`)
is for content the crawler can't reach: JS-rendered SPA sites, or private hosts (which the SSRF
guard blocks by design). A **trusted** caller POSTs the real text.

Per document `{url, title?, content, content_format?}`: a missing `url` is an error; `html` content
is run through `html_to_text` on the whole doc (trusted — **no quality or knowledge gate**); empty
content is an error; then the same `content_hash` → upsert-by-hash → `chunk_markdown` → embed →
`replace_document` path as the crawler. There is **no `force` option** here (re-ingesting unchanged
content is a no-op).

Because both paths share the sink and chunker, crawled and ingested content are **indistinguishable
at retrieval time**; they differ only as `kind = 'crawl'` vs `'ingest'` on the `crawl_run` row.

Back to [[wiki/knowledge/crawler]].
