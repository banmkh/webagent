# Code Review

## Status
PASS

## Findings
- **MEDIUM** `src/copilot/app.py:91-100` (lifespan try/except) + `tests/test_app.py:131` + `tests/test_cors.py:26` — the diff changed the real call site to `init_knowledge_index(cfg, embedder=embedder)`, but two pre-existing tests still monkeypatch it with `lambda cfg: None` (single positional arg, no `embedder` kwarg). Calling the lambda now raises `TypeError`, which is silently swallowed by the lifespan's broad `except Exception` and logged as "Knowledge index initialization failed (e.g. fastembed not installed)". Verified by running `pytest tests/test_app.py::test_question_returns_answered_with_citations tests/test_cors.py -s --log-cli-level=WARNING`: the warning fires even though fastembed *is* installed — the tests still pass, but only because the no-op intent is defeated by exception-swallowing rather than actually executing. Fix: update both lambdas to `lambda cfg, embedder=None: None`.

## Passing
- `pg_index.py` cosine query: placeholder/param ordering verified correct for both the site-scoped and unscoped branches (SELECT `%s` → WHERE `%s` → ORDER BY `%s` → LIMIT `%s` lines up with `params` append order).
- `PgPlanStore.claim_plan`: atomic conditional `UPDATE ... RETURNING`, correct not-found-vs-conflict disambiguation reusing the same connection/transaction via `_fetch(..., conn=conn)`, correct commit-on-clean-exit via `async with conn:`.
- `db.py`/`store.py`/`pg_index.py` psycopg imports are all lazily deferred into constructors/functions — confirmed base test env (`DATABASE_URL` unset) never imports psycopg; `format_vector`/schema/DSN plumbing centralized in one module per plan.
- SSRF guard (`ssrf.py`) re-resolves per fetch, rejects on any private/loopback/link-local/reserved/multicast IP among multi-A results (DNS-rebind safe); `HttpFetcher` disables redirects and re-checks per call.
- Ran the full suite live: `DATABASE_URL` unset → **183 passed, 5 skipped** (matches claim exactly); against a real running pgvector container (`docker ps` showed `copilot-pgtest` on :55432) → all 5 `test_pg_integration.py` tests pass for real, not just skip-clean.
- Admin auth (`verify_admin_token`) correctly fails closed when no token is configured, unlike `/v1/chat`'s dev pass-through — matches plan item 8.
- Crawler is cleanly dependency-injected (`fetch`/`sink`/`embedder`); `should_reindex` and `content_hash` are pure and unit-tested; `PgCrawlSink.replace_document` does insert+delete+reinsert inside one connection with a single `conn.commit()`.
- No edits outside the declared scope (`actions.py`, `guardrails.py`, `sensitivity.py`, `widget/**` untouched, confirmed via `git diff --staged --stat`).

## Notes for follow-up
- `db.py:85-91` `format_vector` uses `repr(float(v))`, which can emit scientific notation (e.g. `1e-05`) for very small magnitudes; pgvector's literal parser accepts it, but worth a comment noting this is intentional if a future reader is unsure.
