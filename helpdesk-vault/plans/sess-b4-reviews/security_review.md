# Security Review

## Status
PASS

## Findings
None at MEDIUM+ severity.

- **LOW** `src/copilot/crawl/extract.py:56` (`extract_main_html`) — the regex-based `<main>`/`<article>`/`role="main"` extractor is a narrowing heuristic only (per its own docstring) and never re-admits content Layer-1 dropped, but a page author could nest a `<script>` inside `<main>` that survives into `_visible_text`/chunk text since `_SCRIPT_STYLE_RE` is applied to the whole `html` before `_TAG_RE`, not re-applied after `extract_main_html` selects the substring — in practice the same regex is used in `html_to_text`'s call to `html2text`, so this is inert (html2text itself strips script/style). No remediation required; noted for completeness only.

## Passing
- `/v1/chat/stream` uses the identical `Depends(verify_service_token)` FastAPI dependency as `/v1/chat`; because dependency resolution happens before the endpoint body (and therefore before `StreamingResponse`/the generator is ever constructed), a missing/invalid token short-circuits to the existing `_AuthError` exception handler and returns a plain `401` JSON body — never a half-open SSE stream. Confirmed by `tests/test_stream.py::test_stream_401_without_token` and `::test_stream_uses_same_auth_as_chat`.
- Both `_run_chat_and_persist` exception paths (`_ChatError`) and the stream's own broad `except Exception` fallback emit only the fixed string `"An internal error occurred"` plus `correlation_id` — no exception message, traceback, or internal state is serialized into the SSE `error` event or the plain-JSON error response (`src/copilot/app.py:246-271, 322-330`).
- `nodes/classify.py`, `nodes/generate.py`, `nodes/evaluate.py` now log `type(exc).__name__` only, never `str(exc)` — verified in all three diffs; avoids leaking prompt/context/key-fragment content that could be embedded in exception messages (e.g. HTTP client error bodies).
- Crawl gates (`extract.passes_quality_gate`, `knowledge_score.KnowledgeClassifier`, `discovery` sitemap-index handling) operate strictly downstream of the already-guarded fetcher: no gate calls `fetch()`/network again, and the knowledge-score gate calls only the local `Embedder.embed()` (FastEmbed, offline) — zero additional network or LLM calls, as required.
- Sitemap-index recursion (`discovery.py:145-176`) is same-domain gated per hop (`same_domain(base_url, sm)` / `same_domain(base_url, child)` before enqueue), capped at `MAX_SITEMAP_FETCHES=10` total fetches via the `while work and fetches < MAX_SITEMAP_FETCHES` loop, deduplicated via `seen_sitemaps`, and only recurses one level deep (`depth == 0` gate on expanding a child index) — a hostile nested sitemap-index cannot cause unbounded or cross-domain fetches.
- All new gates (`quality_gate`, `knowledge_gate`, `DEFAULT_EXCLUDE_PATHS`) are strictly narrowing: they run after `assert_url_allowed` (SSRF), `same_domain`, robots, and `UrlFilter` and can only `continue`/drop, never re-admit a URL already rejected upstream. Gate exceptions fail neutral (page kept with its Layer-1 verdict), consistent with "never break the crawl" but does not weaken the SSRF/domain boundary since it only affects post-fetch content decisions, not URL admission.
- `pg_index.py`'s new `document.url` column selection and `retrieve.py`'s citation `url` field expose only the crawled/ingested page's own public URL (host content), not the Postgres DSN, credentials, or any internal identifier.
- `actions.py`, `guardrails.py`, and `graph.py` (which implements `run_confirm`) are untouched in this diff (confirmed via `git diff main --stat`) — level non-downgrade, IDOR arg rejection, single-use plan claim, and L3 second-factor lock are unmodified.

## Out of scope / assumptions
- Did not re-audit `crawl/ssrf.py` or `crawl/fetcher.py` (unchanged in this diff); relied on their pre-existing guarantees as the "Layer 1" boundary this branch's gates sit behind.
- Did not run the test suite per instructions (reported green, 235 passed); relied on `tests/test_stream.py` and `tests/test_crawl_gates.py` contents (read, not executed) to corroborate behavior.
- `knowledge/chunker.py` and `ingest.py` diffs (url/chunk plumbing) reviewed only for the `url` field's provenance, not for unrelated logic changes.
