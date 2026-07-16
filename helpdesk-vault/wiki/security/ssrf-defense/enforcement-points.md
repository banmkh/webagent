---
type: security
tags: [ssrf, enforcement, redirects, sitemap]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/crawler.py", "src/copilot/crawl/fetcher.py", "src/copilot/crawl/discovery.py"]
---

# Enforcement points

The guard is not called once and forgotten — it wraps every place a request could originate:

- **Base URL, first.** `crawl_site` (`src/copilot/crawl/crawler.py:130`) calls `assert_url_allowed(base_url)` **before any discovery or fetch**, so a hostile seed is rejected before it can influence anything downstream. See [[wiki/knowledge/crawler]].
- **Every fetch.** `HttpFetcher.__call__` (`src/copilot/crawl/fetcher.py`) **re-runs `assert_url_allowed` on every single fetch** — discovered links, sitemap URLs, and BFS candidates are all re-checked at fetch time, not just at enqueue time.
- **Redirects disabled.** The client is `httpx.Client(follow_redirects=False)`. A 3xx pointing at an internal host is never followed automatically — combined with per-fetch re-resolution, a redirect-to-internal can't slip through.
- **Same-domain sitemap following.** `discover_urls` (`src/copilot/crawl/discovery.py`) follows only **same-domain** `Sitemap:` entries, so a hostile `robots.txt` on the target can't use the crawler as a confused deputy to hit a third-party or internal host.

Hub: [[wiki/security/ssrf-defense]]
