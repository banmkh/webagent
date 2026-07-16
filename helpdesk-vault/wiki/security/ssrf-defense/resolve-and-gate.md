---
type: security
tags: [ssrf, resolution, gate, fail-closed, schemes]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/ssrf.py"]
---

# Resolution and the gate — resolve_host + assert_url_allowed

`resolve_host(host)` (`ssrf.py:42`) calls `socket.getaddrinfo(host, None)` and returns **all** resolved IPs. A `socket.gaierror` (unresolvable host) is translated into `SsrfError` — fail-closed: a name that won't resolve is rejected, not attempted.

`assert_url_allowed(url, allow_private=False)` (`ssrf.py:51`) is the single choke point (`SsrfError` subclasses `ValueError`, `ssrf.py:18`):

1. Reject any scheme not in `ALLOWED_SCHEMES = {http, https}` (`ssrf.py:15`) — no `file:`, `gopher:`, `ftp:`, `data:`, etc.
2. Reject a URL with no host.
3. **Always resolve the host**, even in dev mode (so an unresolvable host always fails).
4. If `allow_private` (the dev opt-in), return after resolving — skipping only the IP check.
5. Otherwise, iterate every resolved IP: **one blocked IP rejects the whole hostname.**

DNS-rebinding property: [[wiki/security/ssrf-defense/dns-rebinding]].

Hub: [[wiki/security/ssrf-defense]]
