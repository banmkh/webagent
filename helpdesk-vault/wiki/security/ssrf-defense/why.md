---
type: security
tags: [ssrf, threat-model, cloud-metadata]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/crawler.py", "src/copilot/crawl/discovery.py"]
---

# Why the SSRF guard exists

A crawl target's base URL, its `robots.txt` `Sitemap:` lines, its sitemap `<loc>` entries, and every link it advertises are all **untrusted input**. Without a guard, an attacker could point the crawler at `http://169.254.169.254/…` (cloud instance metadata), `http://localhost:…` (internal admin services), or an RFC1918 address on the deployment's private network — the classic Server-Side Request Forgery confused-deputy attack.

Hub: [[wiki/security/ssrf-defense]]
