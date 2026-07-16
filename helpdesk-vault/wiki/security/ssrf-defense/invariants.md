---
type: security
tags: [ssrf, invariants, security-contract, fail-closed]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/ssrf.py", "src/copilot/crawl/fetcher.py"]
---

# SSRF invariants — the security contract

- Fail closed on anything unparseable or unresolvable.
- Only http/https; only publicly-routable IPs.
- Re-resolution before every fetch (defeats DNS rebinding and redirect-to-internal).
- One private IP rejects the entire hostname.
- Redirects disabled in the fetcher.
- `allow_private` is production-blocked.

Hub: [[wiki/security/ssrf-defense]]
