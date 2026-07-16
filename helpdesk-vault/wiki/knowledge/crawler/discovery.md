---
type: knowledge
tags: [crawler, sitemap, discovery, ssrf]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/discovery.py"]
---

# Discovery — robots → sitemaps → BFS

`discover_urls` (`discovery.py:99`) collects candidate URLs in fixed order, all constrained to
the **same domain**:

1. **robots.txt** (`_load_robots`, `discovery.py:74`) fetched once. *Any* failure → allow all
   (permissive). `can_fetch` decides per-URL; a parser exception is treated as allowed.
2. **Sitemaps** — from robots `Sitemap:` lines plus `/sitemap.xml`, **same-domain only**, so a
   hostile robots.txt can't point at a third-party host (confused-deputy defense). A
   `<sitemapindex>` is followed **one level deep** only; fetches capped at `MAX_SITEMAP_FETCHES`
   (10, `discovery.py:22`). `parse_sitemap` (`discovery.py:52`) is namespace-agnostic, returns `[]`
   on parse error.
3. **BFS** over same-domain links (`extract_links`, `discovery.py:36` — absolute, same-domain,
   http(s), deduped, fragments dropped) until `max_pages`. A page is enqueued only if it returns
   `< 400` with an HTML content type.

`add()` marks a URL `seen` **first**, then rejects if off-domain, already seen, or robots-disallowed,
else defers to `url_filter.allow`. The **base URL is never filtered** — even a narrow
`include_paths` still lets BFS start from the seed.

Back to [[wiki/knowledge/crawler]].
