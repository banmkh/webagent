# Security Review

## Status
PASS

## Findings
None at MEDIUM+ severity.

- **LOW** `src/copilot/knowledge/loader.py:23-31` — `load_corpus` follows `Path.glob`/symlinks under `knowledge_dir` without resolving/containment-checking against `root`; a symlink placed inside the corpus dir could cause a file outside it to be read and its content surfaced (with a spoofed relative `source` label) in answers/citations. Not exploitable today since `KNOWLEDGE_DIR` is operator/startup-only config, not user input — hygiene fix: `path.resolve().is_relative_to(root.resolve())` before reading. No action needed to pass this gate.
- **LOW** `src/copilot/knowledge/index.py:24-32` — `init_knowledge_index` failure (e.g. missing `fastembed`) is caught broadly in `app.py:69-76` and logged with `exc_info=True`; confirmed the exception path carries no secrets (no API keys/tokens touch this code path), so this is fine as-is, noted only for completeness.

## Passing
- **Isolation confirmed**: `graph.py` routes `category == "question"` only to `retrieve → {generate|respond}`; `_after_classify`/`_after_retrieve` never reach `build_plan`/`guard`/`execute`, no plan/store object is touched, no `Action` is registered or dispatched. `git diff --stat` shows `actions.py`, `guardrails.py`, `sensitivity.py` are absent from the diff — confirmed unchanged.
- **No PII/host-context leak**: `retrieve_node` and `generate_node` read only `state["message"]` and chunk `text`/`title`; `host_context`, `session_ref`, `user_ref`, `page_url` never appear in either node or in the LLM prompt (`generate.py:22-30`). Citations are `{source, title}` where `source` is always `path.relative_to(root)` (`loader.py:31`) — never absolute.
- **No prompt-injection surface**: `generate_node`'s LLM call carries a fixed system prompt and a delimited `CONTEXT:`/`QUESTION:` block, no action catalog, no tool schema — a malicious chunk has nothing to invoke. Sound for an operator-controlled corpus.
- **Abstain decided in code, not by the LLM**: `Retriever.retrieve` (`retriever.py:13-15`) filters `score >= min_score` before any LLM call; `retrieve_node` short-circuits to abstain on empty results before `generate` runs.
- **No secrets in new code**: `.env.example`/`config.py` additions (`KNOWLEDGE_DIR`, `KB_TOP_K`, `KB_MIN_SCORE`, `EMBED_MODEL`) are non-sensitive; nothing logged.

## Out of scope / assumptions
- Future crawler/sitemap ingestion (untrusted corpus, injection via scraped content) — explicitly deferred per plan, not audited.
- `fastembed`/ONNX model supply-chain (pinned via optional extra) not audited — same trust tier as existing deps.
