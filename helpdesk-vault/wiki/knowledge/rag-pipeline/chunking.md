---
type: knowledge
tags: [rag, chunking]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/chunker.py"]
---

# Chunking — one chunk per `##` section

`chunk_markdown(text, source)` (`chunker.py:93`) splits a markdown document into one `Chunk`
per `##` heading section. There is **no sliding token window** — heading-based boundaries keep
chunk identity, and therefore retrieval top-K ordering, reproducible across runs.

Steps:

1. **Split on `^##\s+`.** Content *before* the first `##` becomes an intro chunk, titled from a
   leading `# H1` if present, else the source filename (`chunker.py:121`).
2. **Skip empty sections** — a whitespace-only body is dropped (`chunker.py:119`).
3. **Base id** `f"{source}#{heading_slug}"`; `_slugify` (`chunker.py:30`) lowercases, collapses
   non-alphanumerics to `-`, falls back to `"section"`.
4. **Split oversized sections** via `_split_body` — see [[wiki/knowledge/rag-pipeline/chunk-splitting]].
5. **Disambiguate ids.** A `seen_ids` counter turns repeated headings and split pieces into
   `base`, `base-2`… so every `Chunk.id` is unique (`chunker.py:130`). Order = file position.

Back to [[wiki/knowledge/rag-pipeline]].
