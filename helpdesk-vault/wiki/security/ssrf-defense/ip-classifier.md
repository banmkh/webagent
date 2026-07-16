---
type: security
tags: [ssrf, ip-classifier, fail-closed, cloud-metadata]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/ssrf.py"]
---

# The IP classifier — is_blocked_ip

`is_blocked_ip(ip_str)` (`src/copilot/crawl/ssrf.py:22`) is a **pure function** (unit-tested with no network). It parses the string with `ipaddress.ip_address` and returns `True` (blocked) if the address is any of:

- `is_loopback` — 127.0.0.0/8, `::1`
- `is_private` — RFC1918 (`10/8`, `172.16/12`, `192.168/16`) + IPv6 unique-local
- `is_link_local` — 169.254.0.0/16 (**covers the `169.254.169.254` cloud-metadata endpoint**) + IPv6 fe80::/10
- `is_reserved`
- `is_multicast`
- `is_unspecified` — `0.0.0.0`, `::`

It handles both IPv4 and IPv6. An **unparseable** string → `True` (**fail closed**) — a value the guard can't classify is treated as hostile, never waved through.

Hub: [[wiki/security/ssrf-defense]]
