---
type: ops
tags: [ops, testing, pytest]
updated: 2026-07-16
status: current
sources: ["tests/test_pg_integration.py", "tests/test_stream.py"]
---

# Backend Tests — Knowledge, Crawl & Stream

| File | Coverage |
|------|----------|
| `test_crawl_gates.py` | Main-content extraction, quality gate, knowledge-centroid gate, force re-embed, sitemap-index recursion. |
| `test_crawl.py` | Discovery / caps / robots + extraction + the full crawl pipeline, fully offline. |
| `test_eval_critic.py` | The critic loop, driven by a prompt-dispatching LLM mock. |
| `test_ingest.py` | Direct-ingest offline: stores docs/chunks, skips unchanged content by hash. |
| `test_knowledge.py` | Chunker, loader, store, retriever, and the retrieve/generate nodes. |
| `test_pg_integration.py` | *(skipped unless `DATABASE_URL` reachable)* Schema round-trip, vector search, single-use claim including the concurrent race. |
| `test_stream.py` | The server side of streaming-v1, offline. |
| `test_urlfilter.py` | ID-segment detection, `{id}` templating, glob excludes, budget protection. |

Cross-refs: [[wiki/knowledge/crawler]], [[wiki/concepts/abstain-and-critic]], [[wiki/widget/streaming-client]].

Part of [[wiki/ops/testing]].
