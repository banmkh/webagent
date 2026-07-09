# Design Pattern Review

## Status
PASS

## Findings
- **LOW** `src/copilot/knowledge/index.py:35-39` — `get_knowledge_index()` raises `RuntimeError` when uninitialized, unlike `get_shared_adapter()` in `src/copilot/actions.py:344-350` which lazily self-heals with a fallback instance. This is intentional (plan explicitly calls for it and `retrieve_node` catches the exception to abstain), but the asymmetry with the adapter singleton it's said to "mirror" is worth a one-line note in the module docstring so future readers don't assume full parity.
- **LOW** `src/copilot/knowledge/store.py:32-43` — `KnowledgeStore.search` re-embeds the query on every call via `self._embedder.embed([query])`; fine for `FastEmbedEmbedder`/`FakeEmbedder` today, but if a future embedder has expensive per-call setup this couples call-frequency to embedder cost. No action needed now — flagging only as a watch item, not a defect.

## Passing
- `knowledge/` is cleanly layered: `chunker` (markdown → `Chunk`) → `loader` (fs → chunks, dir-based, documented crawler seam) → `embedder` (Protocol + lazy-import `FastEmbedEmbedder`) → `store` (embeds/normalizes/cosine top-K) → `retriever` (top-K + min_score filter) → `index` (singleton wiring). No file reaches past its neighbor (store doesn't know markdown, retriever doesn't know fastembed, embedder doesn't know Chunk).
- `embedder.py` has zero module-level `fastembed` import; the lazy `import fastembed` lives inside `FastEmbedEmbedder.__init__` with a clear `RuntimeError` + install hint, so `import copilot.knowledge` and offline `pytest` never touch the optional extra — verified no other file in the package imports fastembed.
- `index.py`'s singleton genuinely mirrors `init_shared_adapter`/`get_shared_adapter`'s init/get/reset shape and is exercised the same way (test fixture calls `init_knowledge_index(cfg, embedder=FakeEmbedder())` + `reset_knowledge_index()` teardown, same as adapter tests would reset).
- `retrieve_node` (sync, pure, deterministic) vs `generate_node` (async, LLM) cleanly separates the abstain-before-LLM decision from the extractive-QA call — matches the locked DISCUSS decision and keeps the fake-embedder test path independent of the LLM-mock path.
- Node signatures (`def/async def(state) -> CopilotState`, `{**state, ...}` returns) match the existing `nodes/*.py` convention exactly (compared against `plan.py`, `guard.py`, `execute.py`, `classify.py`); no new node-authoring pattern introduced.
- `citations` never carry absolute paths (`loader.py:31` computes `source` relative to `knowledge_dir`); no node reads `host_context`/`session_ref`/`user_ref`/`page_url` — grep confirms no `docs/raw`/`docs/wiki`/`.claude` references anywhere in the new package.
- Persistence TODO (`store.py:3-5`) and crawler seam (`loader.py:3-6`) are left as documented comments rather than speculative interfaces — appropriately deferred per plan's "out of scope" section, no premature abstraction.

## Notes for follow-up
- None beyond the two LOW items above.
