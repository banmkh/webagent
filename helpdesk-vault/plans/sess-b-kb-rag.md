---
slug: sess-b-kb-rag
branch: feature/sess-b
status: shipped
---

# Plan — Knowledge Base + RAG for the L1 Question Path

Implementation contract for TASK.md (worktree B). Synthesized from the two DISCUSS
perspectives (architecture + robustness/security), which converged. Baseline: `pytest` = **83 passed**.
Shipped: **105 passed** (83 + 22 new). All gates PASS (code / design / security / QA / evaluate).

## Completion checklist
- [x] `src/copilot/knowledge/` package (loader, chunker, store, retriever, embedder, index)
- [x] `src/copilot/nodes/retrieve.py` + `generate.py` nodes
- [x] `graph.py` wired: classify question → retrieve → {generate | respond}
- [x] `state.py` + `result.py` + `respond.py` carry `rag_results` / `citations`
- [x] `config.py` KB settings; `app.py` builds index at startup
- [x] `docs/knowledge/` sample corpus
- [x] `pyproject.toml` fastembed (optional extra) + numpy (core)
- [x] tests green (83 existing + 22 new = 105); reviews at [`sess-b-kb-rag-reviews/`](./sess-b-kb-rag-reviews/)

## Design decisions (locked in DISCUSS)
1. **Two nodes, not one.** `retrieve` (pure: embed + cosine top-K, deterministic) and
   `generate` (LLM). Splitting lets the abstain branch short-circuit **before** any LLM call
   and keeps the fake-embedder test path independent of the LLM-mock path.
2. **Abstain is computed in code, not by the LLM.** If retrieval is empty OR top score
   `< min_score`, skip the LLM entirely and return the fixed abstain string. The LLM is never
   asked to self-judge relevance (removes a hallucination class).
3. **Module-level singleton**, mirroring `init_shared_adapter`/`get_shared_adapter` in
   `actions.py`: `init_knowledge_index(cfg, embedder=None)` (called in `app.py` lifespan) +
   `get_knowledge_index()` (called in the retrieve node). Nodes are plain `async def(state)`
   and cannot take constructor deps, so a process-wide singleton is the only pattern consistent
   with this codebase. Tests inject a fake embedder via `init_knowledge_index(cfg, embedder=Fake())`.
4. **Pluggable embedder Protocol** `embed(texts: list[str]) -> list[list[float]]`. Default
   `FastEmbedEmbedder` lazily imports `fastembed` **inside its constructor** and raises a clear
   `RuntimeError` if missing — so importing the package and running offline tests never triggers
   a network/model fetch. `numpy` is a core dep (cosine); `fastembed` is an optional extra.
5. **Grounding.** generate prompt = strict extractive QA: system instruction "answer ONLY from
   the CONTEXT block; if not answerable, output exactly `<ABSTAIN>`"; retrieved chunks go in a
   delimited CONTEXT block, never merged into the instruction text. The generate LLM call carries
   **no action catalog and no tool/function schema** — even a malicious corpus chunk has nothing
   to invoke.
6. **No host_context leak.** retrieve/generate read only `state["message"]` and chunk text into
   the prompt — never `host_context`/`session_ref`/`user_ref`/`page_url`, and never into a
   citation. Citations expose only paths **relative to `knowledge_dir`** (e.g. `billing/refunds.md`),
   never absolute filesystem paths.
7. **Chunking = deterministic markdown-heading split.** One chunk per `##` section (FAQ-friendly);
   chunk id `f"{relpath}#{heading_slug}"`; order = file sort order + in-file position. No sliding
   token window (nondeterministic boundaries break reproducible top-K).
8. **Abstain status = `STATUS_ANSWERED`** with the fixed string (reuse existing status → no
   `app.py` routing change; the abstain is a clean, honest answer, not a clarification).

## Target files & sequenced steps

### Step 1 — dependencies (`pyproject.toml`)
- Add `numpy>=1.26` to `[project].dependencies`.
- Add `[project.optional-dependencies].embeddings = ["fastembed==0.7.3"]` (pinned; optional so
  `pip install -e .` + offline pytest never pull the ONNX runtime). Adjust pin to a resolvable
  version if 0.7.3 is unavailable — developer verifies.

### Step 2 — `src/copilot/knowledge/` package
- `__init__.py` — export `Chunk`, `Embedder`, `KnowledgeStore`, `Retriever`,
  `init_knowledge_index`, `get_knowledge_index`, `reset_knowledge_index` (test helper).
- `chunker.py` — `@dataclass(frozen=True) Chunk(id, text, source, title)`; `chunk_markdown(text, source) -> list[Chunk]` splitting on `##` (content before the first `##` → an intro chunk titled from a leading `#` or the filename).
- `loader.py` — `load_corpus(knowledge_dir) -> list[Chunk]`: glob `**/*.md` + `**/*.txt` sorted, read UTF-8, compute `source` = path **relative to knowledge_dir**, run `chunk_markdown`. Missing dir → `[]` (documented seam for the future crawler).
- `embedder.py` — `Embedder` Protocol `embed(texts) -> list[list[float]]`; `FastEmbedEmbedder(model_name)` with lazy `import fastembed` in `__init__` (RuntimeError w/ install hint if absent). No module-level fastembed import.
- `store.py` — `KnowledgeStore(embedder)`: `build(chunks)` embeds all chunk texts once (numpy matrix, L2-normalized); `search(query, k) -> list[tuple[Chunk, float]]` = normalized dot-product (cosine) top-K. Persistence seam: a `# TODO: persist/rehydrate embeddings (DB-backed store — later slice)` note; index is in-memory, rebuilt at startup.
- `retriever.py` — `Retriever(store, top_k, min_score)`: `retrieve(query) -> list[tuple[Chunk, float]]` returns top-K filtered by `min_score`.
- `index.py` — module-level `_INDEX` singleton; `init_knowledge_index(cfg, embedder=None)` (default embedder = `FastEmbedEmbedder(cfg.embed_model)`), loads corpus, builds store, wraps in Retriever; `get_knowledge_index()` (raises if uninitialized); `reset_knowledge_index()` for tests.

### Step 3 — config (`config.py`)
Add to frozen `Config` + `load_config()`: `knowledge_dir` (`KNOWLEDGE_DIR`, default `docs/knowledge`),
`kb_top_k` (`KB_TOP_K`, default `4`), `kb_min_score` (`KB_MIN_SCORE`, default `0.3`),
`embed_model` (`EMBED_MODEL`, default `BAAI/bge-small-en-v1.5`). No change to `validate_config`.

### Step 4 — state (`state.py`)
Add `rag_results: list[dict[str, Any]]` (serialized `{source, title, score, text}`) and
`citations: list[dict[str, str]]` (`{source, title}`) to `CopilotState`.

### Step 5 — nodes
- `nodes/retrieve.py` `retrieve_node(state)`: read `state["message"]`, call `get_knowledge_index().retrieve(msg)`. Populate `rag_results` + `citations` (relative source + title only). If empty → set `status=STATUS_ANSWERED` + fixed abstain `answer`, `citations=[]`. Never reads `host_context`.
- `nodes/generate.py` `generate_node(state)`: build extractive-QA messages from `rag_results` text (delimited CONTEXT block, no tool schema); `await llm.chat_completion(messages, temperature=0.0)`. If the model emits the sentinel `<ABSTAIN>` → replace with the fixed abstain string and clear citations. Set `status=STATUS_ANSWERED`, `answer`, keep `citations`. On LLM exception → abstain string (graceful).
- Fixed abstain string defined once (e.g. `knowledge/__init__.py` or a `nodes` const) and imported by both nodes + tests.

### Step 6 — graph (`graph.py`)
- `_after_classify`: add `if state.get("category") == "question": return "retrieve"`.
- Register nodes `retrieve`, `generate` (names don't collide with state keys — verified: keys are `rag_results`/`citations`, not `retrieve`/`generate`).
- Conditional map on classify: `{"build_plan": "build_plan", "retrieve": "retrieve", "respond": "respond"}`.
- Add `_after_retrieve(state)`: `status == STATUS_ANSWERED` (abstain already set) → `"respond"`, else `"generate"`. Conditional edges `retrieve → {generate, respond}`. Plain edge `generate → respond`.

### Step 7 — result/respond (`result.py`, `respond.py`)
- `result.py`: add `citations: list[dict[str, str]] | None = None` to `AgentResult`; in `to_dict()` emit `citations` only when truthy (matches existing non-empty-field contract — no other path changes).
- `respond.py`: `STATUS_ANSWERED` branch passes `citations=state.get("citations")` into `AgentResult`.

### Step 8 — classify stub removal (`nodes/classify.py`)
Replace the `question` branch (lines ~89-98) so it returns only `{**state, "category": "question"}`
— no `status`, no stub `answer`. Routing to retrieve happens in `_after_classify`.

### Step 9 — startup (`app.py`)
In `lifespan`, after `init_shared_adapter`, call `init_knowledge_index(cfg)` inside a
`try/except` that logs a warning and continues on failure (missing fastembed/model in a
non-KB deployment must not crash the app). The retrieve node treats an uninitialized index as
"empty" → abstain, so the app degrades gracefully.

### Step 10 — sample corpus (`docs/knowledge/`)
3–4 small markdown files with `##` sections, e.g. `returns.md` (return policy), `shipping.md`,
`faq.md`. Content chosen so tests can assert a known question retrieves a known source.

### Step 11 — tests
- `tests/conftest.py` (or fixture in test_knowledge): `FakeEmbedder` — deterministic vectors from
  token/keyword hashing so a query sharing keywords with a chunk scores highest. Fixture calls
  `init_knowledge_index(cfg_with_tmp_corpus, embedder=FakeEmbedder())` and `reset_knowledge_index()`
  on teardown.
- `tests/test_knowledge.py`: chunker (heading split, ids, titles), loader (relative source, missing
  dir → []), store (cosine top-K ordering), retriever (min_score filter), generate node (grounded
  answer from mocked `chat_completion` + citations; `<ABSTAIN>` sentinel → fixed string), retrieve
  node (empty/low-score → abstain, no LLM call), no-absolute-path & no-host_context-leak assertions.
- `tests/test_graph.py`: update `test_run_chat_question_returns_answered` — init a fake index,
  mock `chat_completion` for generate, assert `status=="answered"` + grounded answer + citations
  (drop the old stub-string assertion). Add an abstain-path test (question with no corpus match →
  fixed abstain string, LLM not awaited). Assert a question never reaches `plan_node`/`guard`/`store`.
- `tests/test_app.py`: a `/v1/chat` question → 200 `answered` with `citations` (fake index wired
  into the app via `init_knowledge_index(..., embedder=FakeEmbedder())` in the test).

## Risks & mitigations
- **fastembed pin unresolvable / heavy** → it's an optional extra; core install + offline tests
  never touch it. Developer picks a resolvable pin.
- **Node/state-key collision** → verified clean; do not name any node `rag_results`/`citations`.
- **Non-deterministic top-K** → heading chunking + FakeEmbedder keyword vectors = reproducible.
- **Index singleton leaking across tests** → `reset_knowledge_index()` in fixture teardown.
- **app.py in scope** → justified: backend file, mirrors existing `init_shared_adapter` seam,
  does not touch the guardrail engine or widget. Recorded in Change Log.

## Rollback
All changes are additive except the `classify.py` question branch and the
`test_run_chat_question_returns_answered` assertion. Revert = restore the stub branch + old
assertion, drop the `knowledge/` package, `retrieve`/`generate` nodes, and the graph edges.

## Out of scope (documented seams)
Dynamic crawl/sitemap sync (leave `load_corpus` dir-based with a TODO), DOM grounding,
UI-automation, DB-backed persistence (store has an in-memory seam note).
