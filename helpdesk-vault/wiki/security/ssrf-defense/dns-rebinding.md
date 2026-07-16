---
type: security
tags: [ssrf, dns-rebinding, re-resolution]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/ssrf.py"]
---

# Re-resolution defeats DNS rebinding

The critical property is that `assert_url_allowed` **re-resolves on every call** rather than trusting a value from an earlier check. A DNS-rebinding attacker who answers the first lookup with a public IP and a later lookup with `127.0.0.1` gains nothing: the guard resolves again immediately before the fetch it protects.

The gate steps: [[wiki/security/ssrf-defense/resolve-and-gate]].

Hub: [[wiki/security/ssrf-defense]]
