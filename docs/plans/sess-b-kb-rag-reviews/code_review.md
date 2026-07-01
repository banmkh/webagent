# Code Review

## Status
PASS

## Findings
- **LOW** `src/copilot/knowledge/chunker.py:56` — Duplicate `##` heading text in the same file produces duplicate chunk ids (e.g. two `## Same` sections both yield `f.md#same`). Not exercised by any test and `id` isn't currently used as a dict key anywhere, so it's inert today, but a future consumer keying on `id` will silently collide. Suggest appending a numeric suffix on collision within `chunk_markdown`.
- **LOW** `/home/bd/git/helpdesk-b/.env.example` — new KB env vars (`KNOWLEDGE_DIR`, `KB_TOP_K`, `KB_MIN_SCORE`, `EMBED_MODEL`) documented in `config.py`'s docstring and `load_config()` are not added to `.env.example`, breaking the pattern used for every other config key in that file.
- **LOW** `tests/test_app.py:110` / `tests/test_graph.py:20` — `_llm_router` helper is duplicated verbatim across both test files instead of being shared (e.g. via `conftest.py`). Minor duplication, no correctness impact.

## Passing
- `src/copilot/knowledge/store.py:28-30,37-39` — L2-normalization correctly guards divide-by-zero for both empty-norm corpus rows and a zero-norm query vector; `search` returns `[]` early on an empty/uninitialized matrix; `argsort(-scores)[:k]` gives correct descending top-K.
- `chunk_markdown` correctly handles no-headings, pre-first-`##` intro content, and empty files (verified manually: empty text → `[]`, no headings → single filename-titled chunk).
- Graph wiring (`_after_classify` → `retrieve`, `_after_retrieve` → `generate`/`respond`, `retrieve → {generate, respond}`, `generate → respond`) is correct and abstain is set entirely in `retrieve_node` (pure/deterministic) before any LLM call — verified by `test_run_chat_question_abstains_when_no_kb_match` (`mock_llm.assert_awaited_once()`, i.e. only classify's LLM call happens).
- `<ABSTAIN>` sentinel and LLM-exception paths in `generate.py` both correctly reset `citations` and use the shared `ABSTAIN_ANSWER` constant.
- `_dict_to_agent_result` threads `citations=d.get("citations")` correctly; the double dict↔AgentResult conversion (`respond_node.to_dict()` → `_dict_to_agent_result` → route handler's `to_dict()` again) is pre-existing app architecture, not a regression, and citations round-trip correctly through it (verified via `test_run_chat_question_returns_answered`).
- Tests are deterministic and non-tautological: `FakeEmbedder` is a reproducible bag-of-words hash, `test_store_search_top_k_ordering` asserts a real ranking (`["c#1", "a#1"]`), `test_retriever_filters_by_min_score` and abstain tests assert on real thresholds, not mocks-returning-what-was-asserted.
- No leftover stub code: `classify.py`'s old stub `question` branch was cleanly removed, no unused imports found, `STATUS_ANSWERED` import removed from `classify.py` where no longer used.
- `pytest` run: 105 passed (baseline 83 + 22 new), consistent with the plan's target.

## Notes for follow-up
- Consider deduping chunk ids in `chunk_markdown` before any code starts relying on `Chunk.id` uniqueness.
- Sync `.env.example` with the new KB config keys in a follow-up commit.
