# Design Pattern Review

## Status
FAIL (one HIGH finding; no CRITICAL)

## Findings
- **[HIGH]** `docs/contracts/streaming-v1.md:39` vs `src/copilot/app.py:295-329` — the PINNED contract's server rule 1 says "stream tokens from the answerer (`generate`) as they arrive from the LLM," but the implementation runs the full graph to completion and then post-hoc splits the final answer into fixed-size word groups (`_token_pieces`). The doc's own header requires editing it first before either side implements a change; ship an amendment describing the v1 chunking strategy explicitly so the contract stays an honest source of truth for the widget team, rather than leaving code comments as the only place the divergence is explained.
- **[MEDIUM]** `src/copilot/crawl/knowledge_score.py:48-56` — `_cosine`/`_mean_pool` reimplement, in pure Python, math that already exists (numpy-vectorized) in `src/copilot/knowledge/store.py:26-40`. Both crawl/ and knowledge/ already share the `Embedder` protocol and numpy is already a transitive runtime dependency, so a small shared `cosine(a, b)` helper (e.g. in `knowledge/embedder.py` or a new `knowledge/similarity.py`) would remove the duplicate formula rather than reasoning about two independent implementations staying in sync.
- **[LOW]** `src/copilot/crawl/crawler.py:79-95` — `crawl_site` is now a 15-keyword-argument function (`use_default_scopes`, `quality_gate`, `knowledge_gate`, `knowledge_margin`, `force`, plus the pre-existing ten). Each addition individually follows the established DI-seam convention, but the flag list is growing linearly with every crawl feature; consider grouping the gate toggles into a small `GateConfig`/`CrawlOptions` dataclass before the next slice adds more.

## Passing
- `src/copilot/app.py:229-273` — `_run_chat_and_persist` + `_ChatError` is a clean Extract-Method: `/v1/chat` and `/v1/chat/stream` share one code path so the `AgentResult` payload is guaranteed byte-identical between transports, exactly the guarantee the contract requires.
- `src/copilot/crawl/crawler.py:160-233` — the three content gates (default-scope URL filter, post-fetch quality gate, knowledge-centroid gate) are cleanly layered pre-fetch → post-fetch → post-fetch, each narrows-only, each fails neutral on exception, and each records its drop through the same `drop()`/`report()` plumbing — no gate reaches into another's state.
- `src/copilot/knowledge/chunker.py:35-63` — `_split_body` is additive and backward-compatible (`len(body) <= MAX_CHUNK_CHARS` returns `[body]` unchanged), preserving existing chunk identity for the common case while fixing the oversized-section defect.
- No layering violations found: `nodes/*` do not import `crawl/*`, `crawl/*` does not import `app.py`, and the new `crawl → knowledge` dependency (`knowledge_score.py` → `knowledge.embedder`) matches the direction the module already used (`crawler.py` already imported `knowledge.chunker`).
- Exception logging in `nodes/classify.py`, `generate.py`, `evaluate.py` consistently logs only `type(exc).__name__`, never the message — the three call sites are stylistically uniform, not three ad-hoc fixes.

## Notes for follow-up
- `Chunk.url` defaults to `""` and is only ever populated by `pg_index.py`; fine for now but if a second sink/index type is added, worth asserting url-population is a sink contract rather than an implicit convention.


---
## Resolution (author, post-review)
- **HIGH (contract text vs chunking impl)** — RAISED TO MANAGER, not self-resolved.
  `docs/contracts/streaming-v1.md` is pinned + manager-owned (read-only for this
  worktree), and TASK.md item 1 explicitly permits chunking the final answer for v1.
  The divergence from server rule 1 is now documented in-code (`app._token_pieces`
  docstring) and surfaced as a contract question in the session report; the contract
  amendment must merge to main separately.
- **MEDIUM (cosine/mean_pool duplication)** — ACKNOWLEDGED, kept pure-Python by
  design. A comment in `crawl/knowledge_score.py` records the rationale: keeping the
  crawl layer numpy-free makes the classifier unit-testable with any list-returning
  Embedder and pulls no ML runtime into the crawl path. Extracting a shared
  `cosine()` (and refactoring `knowledge/store.py` onto it) is a reasonable future
  cleanup but out of this slice's scope.
- **LOW (crawl_site 15-kwarg)** — NOTED as follow-up: group the gate toggles into a
  `CrawlOptions`/`GateConfig` dataclass before the next crawl slice adds more flags.
