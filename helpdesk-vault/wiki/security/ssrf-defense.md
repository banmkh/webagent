---
type: security
tags: [ssrf, crawler, fetch, dns-rebinding, cloud-metadata, fail-closed]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/ssrf.py", "src/copilot/crawl/fetcher.py", "src/copilot/crawl/crawler.py", "src/copilot/crawl/discovery.py", "src/copilot/config.py"]
---

# SSRF Defense — the crawler can only reach public hosts

**TL;DR:** The crawler fetches attacker-influenced URLs, so an SSRF guard (`ssrf.py`) sits in front of every network call. It allows only http/https, **re-resolves the hostname on every fetch**, and rejects the whole hostname if *any* resolved IP is loopback/private/link-local/reserved/multicast/unspecified — fail-closed on anything unparseable or unresolvable. Redirects are disabled, sitemap following is same-domain only, and the one escape hatch (`CRAWL_ALLOW_PRIVATE`) is blocked in production.

- [[wiki/security/ssrf-defense/why]] — the threat model this guard defeats
- [[wiki/security/ssrf-defense/ip-classifier]] — `is_blocked_ip`, the pure IP check
- [[wiki/security/ssrf-defense/resolve-and-gate]] — `resolve_host` + `assert_url_allowed`
- [[wiki/security/ssrf-defense/dns-rebinding]] — re-resolution defeats DNS rebinding
- [[wiki/security/ssrf-defense/enforcement-points]] — every call site the guard wraps
- [[wiki/security/ssrf-defense/allow-private]] — the production-blocked escape hatch
- [[wiki/security/ssrf-defense/invariants]] — the security contract

Related: [[wiki/knowledge/crawler]] · [[wiki/security/guardrails]] · [[wiki/security/sensitivity-model]] · [[overview]]
