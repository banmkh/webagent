# Design Pattern Review

## Status
PASS

## Findings
- **LOW** `src/copilot/crawl/discovery.py:66` and `:116` — `robots.txt` is fetched twice per crawl (once inside `_load_robots`, again inline in `discover_urls` for the `Sitemap:` lines), duplicating a network round-trip and the parsing logic path. Thread the already-fetched robots text from `_load_robots` (or a small `RobotsInfo` return) into both callers instead of two independent fetches.
- **LOW** `src/copilot/crawl/crawler.py:89` / `discovery.py:71,97,119,125,139` — several broad `except Exception` catches (fetch failures, robots parse failures, sitemap failures) all fold into "skip and continue." This is consistent internally and matches the fail-soft-per-page intent, but a future maintainer adding a new exception type won't get a signal that it's silently swallowed; consider a narrower exception surface from `Fetcher` if this grows.

## Passing
- `PgPlanStore` (`src/copilot/store.py:138`) mirrors `InMemoryPlanStore`'s method shapes and exception semantics exactly (structural `PlanStore` Protocol, same `PlanNotFound`/`PlanConflict` contract, `_row_to_plan` normalizes the returned dict shape) — a genuinely clean seam swap.
- `PgKnowledgeIndex.retrieve()` (`src/copilot/knowledge/pg_index.py:33`) implements the same `KnowledgeIndex` Protocol contract as the in-memory `Retriever`, applies the identical `min_score` abstain floor, and `knowledge/index.py:42` branches once on `cfg.database_url` at construction time — `retrieve_node` stays backend-agnostic.
- Lazy optional-dependency imports (`db.py:75` psycopg, `extract.py:28` html2text) correctly mirror the existing `fastembed` pattern — friendly `RuntimeError`/`PostgresNotInstalled` messages, base test env untouched.
- `crawl_site()` (`crawler.py:68`) takes `fetch`/`sink`/`embedder` as plain injected callables/Protocols, giving full offline testability without mocking frameworks; `PgCrawlSink` is the only concrete implementation of `CrawlSink`, keeping the abstraction honest (no speculative multi-backend generality).
- Crawl package cleanly separates concerns: `ssrf.py` (pure IP classification + guard), `fetcher.py` (HTTP + redirect/timeout handling), `discovery.py` (robots/sitemap/BFS), `extract.py` (HTML→text/hash), `crawler.py` (orchestration + sink) — each importable and testable independently.
- `app.lifespan` (`app.py:79`) and `init_knowledge_index`/`init_shared_adapter` singleton wiring follow the codebase's existing single-switch-on-config pattern; `DATABASE_URL` unset keeps all 150 prior tests on the pure in-memory path, matching the plan's non-negotiable.
- No layering violations found: nothing in this diff touches `docs/raw/` or `docs/wiki/`, and `.claude/` is untouched.
- `verify_admin_token` (`app.py:59`) is correctly kept distinct from `verify_service_token`'s dev pass-through, per the plan's fail-closed admin requirement — no code reuse shortcut that would have weakened it.

## Notes for follow-up
- None beyond the two LOW items above; both are minor and safe to defer.
