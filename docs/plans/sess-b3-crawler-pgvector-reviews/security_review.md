# Security Review

## Status
PASS

## Findings
- **LOW** `src/copilot/crawl/discovery.py:116-129` — `Sitemap:` lines parsed from a crawled site's `robots.txt` are fetched via `fetch(sm)` without a same-domain check (only the SSRF guard applies), so a malicious/compromised crawl target can make the server issue GETs to arbitrary public URLs. Actual KB content ingestion still requires `same_domain(base_url, loc)` in `add()`, so this doesn't inject cross-domain content — only a confused-deputy public-fetch, matching normal sitemap-protocol semantics. No action required; consider restricting sitemap fetches to same-domain if stricter isolation is wanted.
- **LOW** `src/copilot/crawl/fetcher.py:41-46`, `extract.py:47` — no response-size cap on `httpx.Client.get`; a malicious crawl target could serve a very large body or a crafted sitemap XML (entity/attribute blowup via `ElementTree.fromstring`) causing memory pressure. Bounded by `crawl_timeout`/`crawl_max_pages` and requires an admin to point the crawler at the hostile site. Consider `resp.raise_for_status`-style content-length/stream cap as hardening.
- **LOW** `src/copilot/app.py:69-73` — `verify_admin_token` uses `!=` (not `hmac.compare_digest`) for token comparison, a timing side-channel; matches the pre-existing `verify_service_token` pattern (unchanged by this diff) so not a regression, but worth hardening both together.
- **LOW** `src/copilot/app.py:110` — `logger.warning(..., exc_info=True)` on `ensure_schema` failure could echo a driver-formatted DSN (incl. credentials) if psycopg's error message embeds the conninfo string on malformed-DSN errors. No confirmed leak observed in testing; recommend catching and logging only `type(exc).__name__`.

## Passing
- SSRF guard (`ssrf.py`) blocks loopback/private/link-local/reserved/multicast/unspecified for IPv4+IPv6, re-resolves on every fetch (DNS-rebind defense, unit-tested), redirects disabled in `HttpFetcher` (`follow_redirects=False`); `crawl_site`/`__call__`/`guarded` all re-check before each request — fail-closed on unparseable IPs.
- All SQL in `store.py`, `db.py`, `pg_index.py`, `crawler.py` is parameterized (`%s` placeholders); no f-string/`%`-formatting of user data into SQL text. `format_vector()` output is bound as a plain string param and cast `::vector` server-side, never concatenated.
- `verify_admin_token` fails closed exactly per contract: no header → 401, no `service_token` configured → 401, mismatch → 401; verified by `tests/test_admin_crawl.py` (3 explicit 401 cases + 503 for DB-unavailable, all passing).
- `PgPlanStore.claim_plan` uses the exact atomic conditional `UPDATE ... WHERE claimed=false AND expires_at>now() RETURNING`, scoped by `session_ref`, with `_row_to_plan` preserving the same dict shape/fields (`sensitivity_level`, `action_name`, `action_args`) as `InMemoryPlanStore` — no downgrade path found; `actions.py`/`guardrails.py`/`graph.run_confirm` are untouched (confirmed via `git diff --staged --stat`).
- `DATABASE_URL`/`service_token` never directly logged/printed anywhere in the diff (`grep` audit clean); docker-compose dev DB credentials are local-network-only defaults.
- 33/33 new tests (`test_ssrf.py`, `test_admin_crawl.py`, `test_crawl.py`) pass.

## Out of scope / assumptions
- `actions.py`, `guardrails.py`, `sensitivity.py`, `graph.run_confirm` — unchanged, out of scope per task.
- `test_pg_integration.py` requires a live DB; not executed (skips cleanly without `DATABASE_URL`, per design).
- IP-pinning the actual TCP connect to the resolved address (closing the resolve→connect TOCTOU window entirely) not implemented; treated as an accepted residual for a socket-level guard, consistent with the plan's design note.
