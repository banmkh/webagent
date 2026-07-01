# QA Report

## Status
PASS

## Test Results
- `python -m pytest -q` (run 1): `105 passed in 1.35s`
- `python -m pytest -q` (run 2, determinism check): `105 passed in 1.25s` — identical pass count, no `pytest-randomly` plugin installed, so ordering is deterministic by default; RAG top-K results are reproducible via `FakeEmbedder`.
- `tests/test_knowledge.py` isolated: `17 passed in 0.67s`.
- Baseline was 83 passed; delta is exactly +22 new tests → target of 105 met exactly.
- Offline-import invariant: `python -c "import copilot.knowledge, copilot.app, copilot.graph; assert 'fastembed' not in sys.modules"` → `OK: fastembed not imported`.
- `pip show fastembed` → not installed in the venv (confirms no accidental network/model pull during import or test run).
- `fastembed` is declared only under the optional `[project.optional-dependencies] embeddings` extra in `pyproject.toml` (not a default dev dependency), consistent with the offline-import invariant.

## Findings
No failures, errors, or skips in either run. No test raised a fastembed/onnx import error or attempted a model download.

## Sanity: diff scope
`git diff --stat` (tracked changes) touches only: `.env.example`, `pyproject.toml`, `src/copilot/app.py`, `src/copilot/config.py`, `src/copilot/graph.py`, `src/copilot/nodes/classify.py`, `src/copilot/nodes/respond.py`, `src/copilot/result.py`, `src/copilot/state.py`, `tests/test_app.py`, `tests/test_graph.py`.
New untracked files: `src/copilot/knowledge/{__init__,chunker,embedder,index,loader,retriever,store}.py`, `src/copilot/nodes/{generate,retrieve}.py`, `tests/{conftest,test_knowledge}.py`, `docs/knowledge/*.md`, `docs/plans/sess-b-kb-rag.md`.
Confirmed **NOT** in the diff: `actions.py`, `guardrails.py`, `sensitivity.py`, `widget/**` — guardrail/sensitivity surface is untouched.

## Passing
- Full suite green, count matches target exactly (105).
- Determinism confirmed across two runs.
- Offline-import invariant holds (fastembed absent from `sys.modules` and from default install).
- Diff scope respects the guardrail/sensitivity/widget boundary per CLAUDE.md non-negotiables.

## Coverage gaps observed
- No test explicitly asserts that installing/importing the `embeddings` extra is required before `fastembed`-backed embedder code path runs (only `FakeEmbedder` is exercised) — acceptable per slice scope, but worth a follow-up test once a real fastembed adapter lands.
