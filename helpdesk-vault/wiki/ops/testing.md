---
type: ops
tags: [ops, testing, ci, pytest, vitest]
updated: 2026-07-09
status: current
sources: ["tests/conftest.py", "tests/test_app.py", "tests/test_graph.py", "tests/test_ssrf.py", "tests/test_stream.py", "tests/test_pg_integration.py", "widget/src/__tests__", "Dockerfile"]
---

# Testing

**TL;DR:** CI is docker-first — the backend test suite runs inside the Dockerfile builder stage, so a built image is a passed test run. The suite is 20 files / 226 test functions, kept fully offline by a bag-of-words `FakeEmbedder` and prompt-dispatching LLM mocks; Postgres integration tests skip themselves without a reachable `DATABASE_URL`. The widget has a parallel Vitest suite covering the SSE parser, reducer, markdown XSS surface, and the API client.

## Docker-first CI principle

There is no separate CI script that runs tests; the Dockerfile **builder stage** runs `python -m pytest -q`, so **image built = tests passed**. A broken test fails the `docker build`, which fails the pipeline. See [[wiki/ops/docker-and-ci]].

## Offline strategy

The whole backend suite runs without network or API keys:

- **`FakeEmbedder`** (`tests/conftest.py`) — an offline bag-of-words hashing embedder. Chunks that share keywords with the query score highest, and results are reproducible, so top-K assertions are deterministic. It replaces the real fastembed model in tests. Also provides temp KB fixtures. See [[wiki/knowledge/rag-pipeline]].
- **Prompt-dispatching LLM mocks** — the critic and graph tests inject a mock LLM that returns canned responses keyed on the prompt, so classify → generate → evaluate flows run without a real model.
- **Postgres integration tests skip** without a reachable `DATABASE_URL` (`tests/test_pg_integration.py`) — the suite is green on a bare `pip install -e ".[dev]"`, and the pg path is exercised under compose.

## Backend test files (20 files, 226 functions)

| File | Coverage |
|------|----------|
| `conftest.py` | `FakeEmbedder` (offline hashing embedder, keyword-sharing chunks score highest, reproducible top-K) and temp KB fixtures. |
| `test_actions.py` | The action catalog (`search_products`, `get_faq_answer`, `update_profile`, `checkout`, `delete_account`), `get_action`, `_validate_args`, and `HTTPCall` construction. |
| `test_admin_crawl.py` | Service token **required even in dev** for `/v1/admin/crawl`; 401 without it. |
| `test_admin_ingest.py` | Admin token, DB-required behavior, and body validation for direct ingest. |
| `test_app.py` | Broad `TestClient` integration: healthz, uniform error shape, L1/L2/L3 flows, confirm/verify, level-downgrade rejection, auth gate, startup config guard, and L3 hard-refuse outside dev mode. |
| `test_classify_model.py` | The `CLASSIFY_MODEL` model-selection seam. |
| `test_cors.py` | The `COPILOT_CORS_ORIGINS` allowlist. |
| `test_crawl_gates.py` | Main-content extraction, the quality gate, the knowledge-centroid gate, force re-embed, and sitemap-index recursion. |
| `test_crawl.py` | Discovery / caps / robots + extraction + the full crawl pipeline, fully offline. |
| `test_eval_critic.py` | The critic loop, driven by a prompt-dispatching LLM mock. |
| `test_graph.py` | Router functions `_after_classify` / `_after_generate` / `_after_guard` / `_after_manager` / `_after_retrieve`, plus mocked end-to-end runs. |
| `test_guardrails.py` | The sensitivity→route map (L1 execute / L2 confirm / L3 verify), `DevStubVerifier`, and `enforce_verification`. |
| `test_ingest.py` | Direct-ingest offline: stores docs/chunks, skips unchanged content by hash. |
| `test_knowledge.py` | Chunker, loader, store, retriever, and the retrieve/generate nodes. |
| `test_llm_retry.py` | *(new / uncommitted)* Retry of transient 429 / 5xx / malformed responses; **402 is NOT retried**. |
| `test_node_observability.py` | Silent exception fallbacks must log the exception **type only, never the message** — a swallowed 402 once hid for hours, and messages can leak prompt/key fragments. |
| `test_pg_integration.py` | *(skipped unless `DATABASE_URL` reachable)* Schema round-trip, vector search, and the single-use claim including the concurrent race. |
| `test_sensitivity.py` | Sensitivity enum ordering, `parse_level`, and `is_downgrade`. |
| `test_ssrf.py` | IP classification: loopback / private / link-local / multicast / IPv6 / unparseable all blocked, public allowed; resolve-and-reject; no real network. |
| `test_stream.py` | The server side of streaming-v1, offline. |
| `test_urlfilter.py` | ID-segment detection, `{id}` templating, glob excludes, and budget protection. |

Cross-references: guardrails/sensitivity → [[wiki/security/sensitivity-model]] and [[wiki/security/guardrails]]; SSRF → [[wiki/security/ssrf-defense]]; graph routers → [[wiki/architecture/agent-graph]]; critic → [[wiki/concepts/abstain-and-critic]]; retry/observability → [[wiki/llm/failure-modes]]; crawl → [[wiki/knowledge/crawler]]; streaming → [[wiki/widget/streaming-client]].

## Widget test suite (Vitest + @testing-library/preact)

The Vitest config lives in `widget/vite.config.ts` (jsdom environment). Tests live in `widget/src/__tests__/`:

- `color.test.ts` — `safeColor` accept/reject cases.
- `theming.test.tsx` — accent CSS var, breakout fallback, position, title escaping.
- `auto.test.ts` — config reading, `init`, shadow-root creation, the double-init guard, the no-auto-send invariant, and that the token never reaches the DOM or console.
- `sse.test.ts` — SSE parser edge cases.
- `reducer.test.ts` — all reducer transitions.
- `host-context.test.ts` — anon-id generation and the localStorage fallback.
- `messages.test.tsx` — per-status `AgentResultView` rendering.
- `markdown.test.tsx` — the XSS suite plus a **static guard** that `innerHTML`/`dangerouslySetInnerHTML` never appear in source.
- `api.test.ts` — all `ApiClient` variants, the fallback-latch semantics, and abort paths.
- `CopilotWidget.test.tsx` — cancel, streaming, and unmount-abort behavior.

These map directly onto the invariants in [[wiki/widget/rendering-and-theming]] and the client behavior in [[wiki/widget/streaming-client]].

## See also

- [[wiki/ops/docker-and-ci]] — the builder-stage pytest gate
- [[wiki/knowledge/rag-pipeline]] — the FakeEmbedder's real counterpart
- [[wiki/security/ssrf-defense]] — what `test_ssrf.py` locks down
- [[wiki/llm/failure-modes]] — retry policy and observability rules under test
- [[wiki/widget/streaming-client]] · [[wiki/widget/rendering-and-theming]] — widget suite targets
- [[wiki/history/slices]] — test counts by slice
- [[overview]]
