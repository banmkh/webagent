---
type: ops
tags: [ops, configuration, environment]
updated: 2026-07-16
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# Crawl Config

| Variable | Default | Purpose |
|----------|---------|---------|
| `CRAWL_MAX_PAGES` | `50` | Page budget per crawl. |
| `CRAWL_TIMEOUT` | `10.0` | Per-request timeout (seconds). |
| `CRAWL_USER_AGENT` | `copilot-crawler/0.1` | UA string, matched against `robots.txt`. |
| `CRAWL_KNOWLEDGE_GATE` | `true` | Enable the knowledge-centroid relevance gate. |
| `CRAWL_KNOWLEDGE_MARGIN` | `0.05` | Gate margin; larger keeps more pages. |
| `CRAWL_ALLOW_PRIVATE` | *(empty)* | **DEV ONLY** — relaxes SSRF defense to allow localhost/private addresses. Blocked when `COPILOT_DEV_MODE=false`. |

Crawler internals + gates: [[wiki/knowledge/crawler]]; SSRF defense: [[wiki/security/ssrf-defense]].

Part of [[wiki/ops/configuration]].
