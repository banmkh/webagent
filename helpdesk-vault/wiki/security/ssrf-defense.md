---
type: security
tags: [ssrf, crawler, fetch, dns-rebinding, cloud-metadata, fail-closed]
updated: 2026-07-09
status: current
sources: ["src/copilot/crawl/ssrf.py", "src/copilot/crawl/fetcher.py", "src/copilot/crawl/crawler.py", "src/copilot/crawl/discovery.py", "src/copilot/config.py"]
---

# SSRF Defense — the crawler can only reach public hosts

**TL;DR:** The crawler fetches attacker-influenced URLs, so an SSRF guard (`ssrf.py`) sits in
front of every network call. It allows only http/https, **re-resolves the hostname on every
fetch**, and rejects the whole hostname if *any* resolved IP is loopback/private/link-local/
reserved/multicast/unspecified — fail-closed on anything unparseable or unresolvable. Redirects
are disabled, sitemap following is same-domain only, and the one escape hatch
(`CRAWL_ALLOW_PRIVATE`) is blocked in production.

## Why this exists

A crawl target's base URL, its `robots.txt` `Sitemap:` lines, its sitemap `<loc>` entries, and
every link it advertises are all **untrusted input**. Without a guard, an attacker could point
the crawler at `http://169.254.169.254/…` (cloud instance metadata), `http://localhost:…`
(internal admin services), or an RFC1918 address on the deployment's private network — the
classic Server-Side Request Forgery confused-deputy attack.

## The IP classifier — `is_blocked_ip`

`is_blocked_ip(ip_str)` (`src/copilot/crawl/ssrf.py:22`) is a **pure function** (unit-tested with
no network). It parses the string with `ipaddress.ip_address` and returns `True` (blocked) if the
address is any of:

- `is_loopback` — 127.0.0.0/8, `::1`
- `is_private` — RFC1918 (`10/8`, `172.16/12`, `192.168/16`) + IPv6 unique-local
- `is_link_local` — 169.254.0.0/16 (**covers the `169.254.169.254` cloud-metadata endpoint**) + IPv6 fe80::/10
- `is_reserved`
- `is_multicast`
- `is_unspecified` — `0.0.0.0`, `::`

It handles both IPv4 and IPv6. An **unparseable** string → `True` (**fail closed**) — a value the
guard can't classify is treated as hostile, never waved through.

## Resolution — `resolve_host`

`resolve_host(host)` (`ssrf.py:42`) calls `socket.getaddrinfo(host, None)` and returns **all**
resolved IPs. A `socket.gaierror` (unresolvable host) is translated into `SsrfError` — again
fail-closed: a name that won't resolve is rejected, not attempted.

## The gate — `assert_url_allowed`

`assert_url_allowed(url, allow_private=False)` (`ssrf.py:51`) is the single choke point:

1. Reject any scheme not in `ALLOWED_SCHEMES = {http, https}` (`ssrf.py:15`) — no `file:`,
   `gopher:`, `ftp:`, `data:`, etc.
2. Reject a URL with no host.
3. **Always resolve the host**, even in dev mode (so an unresolvable host always fails).
4. If `allow_private` (the dev opt-in), return after resolving — skipping only the IP check.
5. Otherwise, iterate every resolved IP: **one blocked IP rejects the whole hostname.**

`SsrfError` subclasses `ValueError` (`ssrf.py:18`).

### Re-resolution defeats DNS rebinding

The critical property is that `assert_url_allowed` **re-resolves on every call** rather than
trusting a value from an earlier check. A DNS-rebinding attacker who answers the first lookup with
a public IP and a later lookup with `127.0.0.1` gains nothing: the guard resolves again
immediately before the fetch it protects.

## Enforcement points

The guard is not called once and forgotten — it wraps every place a request could originate:

- **Base URL, first.** `crawl_site` (`src/copilot/crawl/crawler.py:130`) calls
  `assert_url_allowed(base_url)` **before any discovery or fetch**, so a hostile seed is rejected
  before it can influence anything downstream. See [[wiki/knowledge/crawler]].
- **Every fetch.** `HttpFetcher.__call__` (`src/copilot/crawl/fetcher.py`) **re-runs
  `assert_url_allowed` on every single fetch** — discovered links, sitemap URLs, and BFS
  candidates are all re-checked at fetch time, not just at enqueue time.
- **Redirects disabled.** The client is `httpx.Client(follow_redirects=False)`. A 3xx pointing at
  an internal host is never followed automatically — combined with per-fetch re-resolution, a
  redirect-to-internal can't slip through.
- **Same-domain sitemap following.** `discover_urls` (`src/copilot/crawl/discovery.py`) follows
  only **same-domain** `Sitemap:` entries, so a hostile `robots.txt` on the target can't use the
  crawler as a confused deputy to hit a third-party or internal host.

## The one escape hatch — `CRAWL_ALLOW_PRIVATE`

`allow_private=True` (env `CRAWL_ALLOW_PRIVATE`) is a **local-development** opt-in so a dev site on
`localhost` can be crawled. It still requires an http/https scheme and a resolvable host — it only
skips the non-public-IP rejection, re-opening the full SSRF surface. `validate_config`
(`src/copilot/config.py:87`) raises a `RuntimeError` at startup if it is set in production, so it
can never be enabled by accident on a deployed instance.

## Invariants (the security contract)

- Fail closed on anything unparseable or unresolvable.
- Only http/https; only publicly-routable IPs.
- Re-resolution before every fetch (defeats DNS rebinding and redirect-to-internal).
- One private IP rejects the entire hostname.
- Redirects disabled in the fetcher.
- `allow_private` is production-blocked.

## See also

- [[wiki/knowledge/crawler]] — the pipeline this guard protects
- [[wiki/security/guardrails]] — the action-side guardrails (sensitivity, single-use plans)
- [[wiki/security/sensitivity-model]] — server-authoritative risk levels
- [[wiki/ops/configuration]] — `CRAWL_ALLOW_PRIVATE` and other crawl env vars
- [[overview]]
