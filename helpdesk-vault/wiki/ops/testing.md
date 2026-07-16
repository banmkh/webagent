---
type: ops
tags: [ops, testing, ci, pytest, vitest]
updated: 2026-07-16
status: current
sources: ["tests/conftest.py", "tests/test_app.py", "tests/test_graph.py", "tests/test_ssrf.py", "tests/test_stream.py", "tests/test_pg_integration.py", "widget/src/__tests__", "Dockerfile"]
---

# Testing

**TL;DR:** CI is docker-first — the backend suite (20 files / 226 test functions)
runs inside the Dockerfile builder stage, so a built image is a passed test run.
It stays fully offline via a bag-of-words `FakeEmbedder` and prompt-dispatching
LLM mocks; Postgres integration tests skip without a reachable `DATABASE_URL`. The
widget has a parallel Vitest suite.

## Contents

- [[wiki/ops/testing/docker-first-ci]] — the builder-stage pytest gate: image built = tests passed.
- [[wiki/ops/testing/offline-strategy]] — FakeEmbedder, prompt-dispatching mocks, pg skip.
- [[wiki/ops/testing/backend-tests-app-flows]] — conftest, actions, admin, app, classify, cors.
- [[wiki/ops/testing/backend-tests-graph-security]] — graph routers, guardrails, ssrf, observability, retry.
- [[wiki/ops/testing/backend-tests-knowledge-crawl]] — crawl, ingest, knowledge, pg, stream, urlfilter.
- [[wiki/ops/testing/widget-test-suite]] — the 10-file Vitest suite (SSE, reducer, markdown XSS, api client).

## See also

- [[wiki/ops/docker-and-ci]] — the builder-stage pytest gate
- [[wiki/knowledge/rag-pipeline]] · [[wiki/security/ssrf-defense]] · [[wiki/llm/failure-modes]] — suite targets
- [[wiki/widget/streaming-client]] · [[wiki/widget/rendering-and-theming]] · [[wiki/history/slices]] · [[overview]]
