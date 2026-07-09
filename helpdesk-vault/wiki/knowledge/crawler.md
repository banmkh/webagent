---
type: knowledge
tags: [crawler, ingest, ssrf, gates, sitemap, dashboard, pgvector]
updated: 2026-07-09
status: current
sources: ["src/copilot/crawl/crawler.py", "src/copilot/crawl/discovery.py", "src/copilot/crawl/urlfilter.py", "src/copilot/crawl/extract.py", "src/copilot/crawl/knowledge_score.py", "src/copilot/crawl/fetcher.py", "src/copilot/crawl/__main__.py", "src/copilot/ingest.py", "src/copilot/dashboard.py"]
---

# Crawler — discover, gate, chunk, embed, upsert

**TL;DR:** The crawler turns a public documentation/help site into knowledge-base chunks
through a fixed pipeline — **discover → fetch → extract → gate → chunk → embed → upsert** —
guarded at three points so junk (catalog, cart, login) never reaches the corpus. Every gate is
**drop-only** (it can remove a URL/page but never re-admit one an earlier stage dropped), and
every *post-fetch* gate **fails neutral** (an exception keeps the page rather than losing real
content). A separate `ingest.py` path lets a trusted host POST real page text directly — same
sink/hash/chunking, **no gates** — for SPA or private sites the crawler can't reach.

The entry point is `crawl_site` (`src/copilot/crawl/crawler.py:78`). SSRF defense wraps the
whole thing — see [[wiki/security/ssrf-defense]].

## The pipeline, end to end

`crawl_site` runs in this order (`crawler.py:130` onward):

1. **`assert_url_allowed(base_url)` FIRST** — before any discovery or fetch. A base URL that
   resolves to a private/internal address is rejected up front. See [[wiki/security/ssrf-defense]].
2. `domain = netloc.lower()`; `sink.ensure_site(domain)` returns the site id.
3. Build a `UrlFilter` and run `discover_urls` — **Gate 1 (URL lexicon) runs inside discovery**,
   so filtered-out junk never counts against `max_pages`. Filtered URLs are recorded.
4. If `knowledge_gate` is on, construct the `KnowledgeClassifier` **once**. If its constructor
   fails, the gate is **disabled** (fail neutral) rather than aborting the crawl.
5. **Per URL:** fetch → skip non-200/non-HTML → extract → Gate 2b (quality) → Gate 2c
   (knowledge centroid) → upsert-by-hash → chunk → embed → `replace_document`.

`CrawlResult` (`crawler.py:30`) accumulates counters — `pages_fetched`, `pages_skipped`,
`chunks_indexed`, `urls_filtered` — plus `errors[]` and `filtered[]`, and serializes via
`as_dict`.

## Discovery — robots → sitemaps → BFS

`discover_urls` (`src/copilot/crawl/discovery.py:99`) collects candidate URLs in a fixed order,
all constrained to the **same domain**:

1. **robots.txt** (`_load_robots`, `discovery.py:74`) is fetched once. *Any* failure → allow
   all (permissive). `can_fetch` decides per-URL crawlability; an exception from the parser is
   treated as allowed.
2. **Sitemaps** — from robots `Sitemap:` lines plus `/sitemap.xml`, but **same-domain only**, so
   a hostile robots.txt can't point the crawler at a third-party host (confused-deputy defense).
   A `<sitemapindex>` is followed **one level deep** only, and total sitemap fetches are capped at
   `MAX_SITEMAP_FETCHES` (10, `discovery.py:22`). `parse_sitemap` (`discovery.py:52`) is
   namespace-agnostic and returns `[]` on a parse error.
3. **BFS** over same-domain links extracted from fetched HTML (`extract_links`, `discovery.py:36`
   — absolute, same-domain, http(s), deduped in insertion order; fragments dropped) until
   `max_pages` is reached. A page is only enqueued if it returns `< 400` with an HTML content type.

`add()` marks a URL `seen` **first**, then rejects it if off-domain, already seen, or disallowed
by robots, else defers to `url_filter.allow`. The **base URL is never filtered** — even a narrow
`include_paths` still lets BFS start from the seed.

## The three gates

### Gate 1 — URL lexicon (pre-fetch, inside discovery)

`UrlFilter` (`src/copilot/crawl/urlfilter.py:75`) decides admission from the URL alone, so obvious
junk is never fetched:

- **`DEFAULT_EXCLUDE_PATHS`** (`urlfilter.py:34`) — 12 globs covering commerce/auth noise:
  `/cart* /checkout* /basket* /login* /logout* /signin* /signup* /register* /account* /search*
  /wishlist* /session*`. `use_default_scopes=True` applies them; user `exclude_paths` are kept
  separate (distinct skip reasons).
- **Template collapse.** `is_id_segment` (`urlfilter.py:50`) flags a path segment as an id when it
  is all-digit, a UUID, `>= 16` hex chars, or "opaque" (length `>= 8` **and** digit density
  `>= 0.3` — which keeps human slugs like `top-10-games` or `guide-2024.html`). `template_of`
  (`urlfilter.py:68`) replaces id segments with `{id}` and drops the query string; at most
  `max_per_template` URLs (default 3, floored `>= 1`) per template are admitted, so a paginated
  catalog of thousands of product pages contributes only a handful of samples.
- **`allow`** (`urlfilter.py:94`) order: default scope → user exclude → include miss → template
  over cap (the template check only fires when the collapsed template differs from the raw path).
  `skip_summary` (`urlfilter.py:114`) reports up to 20 samples plus a `(+N more)` count.

### Gate 2b — content quality (post-fetch)

After fetch, `extract_main_html` (`src/copilot/crawl/extract.py:55`) isolates the first
`<main>` / `<article>` / `role="main"` fragment (falling back to the full body). **Main-content
isolation runs first** so a sitewide `<nav>` outside `<main>` can't sink a clean article. Then
`passes_quality_gate(html, text)` (`extract.py:95`) drops the page when:

- `len(text.strip()) < MIN_CONTENT_CHARS` (200, `extract.py:33`) → "thin content (N chars)", or
- `anchor_text_ratio > MAX_ANCHOR_RATIO` (0.6, `extract.py:37`) → "navigation shell (link ratio X)".

`anchor_text_ratio` (`extract.py:86`) is the fraction of visible text sitting inside `<a>` tags
(0.0 if there are none). Extraction is regex-only (no HTML-parser dependency); `html_to_text`
(`extract.py:61`) lazily imports `html2text` (the `[crawl]` extra) with links/images ignored and
`<h2>` → `##` so the heading chunker splits naturally. A quality-gate **exception fails neutral**
`(True, "")` — the page is kept.

### Gate 2c — knowledge centroid (post-fetch, zero API cost)

`KnowledgeClassifier` (`src/copilot/crawl/knowledge_score.py:64`) is an embedding-centroid
"is this help content?" classifier that reuses the crawl `Embedder` and makes **no network call**.
At construction it embeds and mean-pools two prototype sets **once**:

- `PROTOTYPES_KEEP` — FAQ/answers, help-center troubleshooting, product docs/how-to,
  ToS/policies/support.
- `PROTOTYPES_DROP` — catalog listing, product detail (price + buy), cart/checkout, login/account.

`score(title, text)` (`knowledge_score.py:73`) embeds a probe of `title + text[:500]`
(`_PROBE_CHARS`) and returns `cos(probe, keep) - cos(probe, drop)`. `is_knowledge`
(`knowledge_score.py:79`) keeps the page when `score >= -margin` (default 0.05) — i.e. it only
drops pages that lean *clearly* catalog-side, keeping borderline pages. The classifier is
deliberately pure-Python (the crawl layer stays numpy-free and unit-testable with a fake
`Embedder`). A knowledge-gate **exception fails neutral** `(True, 0.0)`.

## Fetch, upsert, and the sink

`HttpFetcher` (`src/copilot/crawl/fetcher.py:33`) uses `httpx.Client(follow_redirects=False)` with
a configured user agent. On **every** call it **re-runs `assert_url_allowed`** (so a redirect or
DNS change to an internal host can't slip through — redirects are disabled anyway), streams the
body, stops at `MAX_RESPONSE_BYTES` (5 MB, `fetcher.py:18`) by truncating (not raising), drains
`>= 400` responses to empty text, and decodes with `errors="replace"`. See
[[wiki/security/ssrf-defense]].

**Upsert-by-hash:** `content_hash` (`extract.py:110`, SHA-256) is compared against the stored
document hash; an unchanged page is skipped. The `force` flag bypasses **only this hash check** —
nothing else. Extracted text is chunked with `chunk_markdown` (see [[wiki/knowledge/rag-pipeline]]);
an empty result still calls `replace_document(..., [])` (removing stale chunks), otherwise the
chunks are embedded and stored.

`PgCrawlSink` (`crawler.py:247`) is the Postgres `CrawlSink`. Its constructor lazily imports `db`
and runs `ensure_schema`. `ensure_site` (`crawler.py:257`) does `INSERT ... ON CONFLICT (domain)
DO UPDATE RETURNING id`. `replace_document` (`crawler.py:282`) upserts the `document` row
(`ON CONFLICT (site_id, url)`), then **deletes all its chunks and re-inserts** them — wholesale
replacement is the simplest correct upsert. See [[wiki/knowledge/database]].

The `progress` callback (`crawler.py:115`) reports live counters but **swallows every exception**,
so a broken progress sink never fails a crawl.

## The direct-ingest path (no gates)

`ingest_documents(domain, documents, *, sink, embedder, progress=None)`
(`src/copilot/ingest.py:23`) is for content the crawler can't reach: JS-rendered SPA sites, or
private hosts (which the SSRF guard blocks by design). A **trusted** caller POSTs the real text.
Per document `{url, title?, content, content_format?}`: a missing `url` is an error; `html` content
is run through `html_to_text` on the whole doc (trusted — **no quality or knowledge gate**); empty
content is an error; then the same `content_hash` → upsert-by-hash → `chunk_markdown` → embed →
`replace_document` path as the crawler. There is **no `force` option** here (re-ingesting unchanged
content is a no-op). Because both paths share the sink and chunker, crawled and ingested content are
**indistinguishable at retrieval time**; they are only distinguished as `kind = 'crawl'` vs
`'ingest'` on the `crawl_run` row.

## Live tracking + the /dashboard

Every invocation writes one `crawl_run` row (`kind`, `status`, and the same counters), **updated
live during the run** so the dashboard watches them climb. The self-contained
`DASHBOARD_HTML` page (`src/copilot/dashboard.py`) is served at `/dashboard`: vanilla JS, no build
step, no external assets (CSP-friendly, same-origin). It holds an admin Bearer token in
`localStorage['copilot_admin_token']` (dev convenience) and sends it on every request; all data
endpoints are admin-gated server-side, and a 401 surfaces a token banner. It renders a KPI row
(sites/documents/chunks/runs/actions), a crawl-start form (`POST /v1/admin/crawl`) with a live runs
table (status pill, ingest badge, progress bar, per-run counters, duration, errors), a crawled-sites
list, a documents table with a per-chunk detail modal, and a recent-actions/plans audit panel. It
polls every 2.5 s.

## CLI

`python -m copilot.crawl <base_url>` (`src/copilot/crawl/__main__.py:19`) is a local-operator entry
with **no auth gate** (the token-gated equivalent is `POST /v1/admin/crawl`). It requires
`DATABASE_URL` and the `postgres` + `crawl` + `embeddings` extras, wires up `HttpFetcher` +
`PgCrawlSink` + `FastEmbedEmbedder`, applies the knowledge-gate config, closes the fetcher in a
`finally`, and prints `CrawlResult.as_dict` as JSON.

## See also

- [[wiki/security/ssrf-defense]] — the guard that wraps every fetch and the base URL
- [[wiki/knowledge/rag-pipeline]] — the chunker/embedder the crawler feeds into
- [[wiki/knowledge/database]] — `site` / `document` / `chunk` / `crawl_run` schema
- [[wiki/ops/configuration]] — every `CRAWL_*` env var
- [[overview]]
