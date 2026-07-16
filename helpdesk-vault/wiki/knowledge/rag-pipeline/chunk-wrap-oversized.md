---
type: knowledge
tags: [rag, chunking]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/chunker.py"]
---

# `_wrap_oversized` — hard slice guarantee

`_wrap_oversized` (`chunker.py:35`) handles a single paragraph with no blank-line break that still
exceeds `MAX_CHUNK_CHARS`. It packs on whitespace boundaries; a pathological single token longer than
the cap is **hard-sliced** into `[:MAX_CHUNK_CHARS]` windows, so the `<= cap` guarantee holds
unconditionally.

Called by `_split_body` — see [[wiki/knowledge/rag-pipeline/chunk-splitting]].

Back to [[wiki/knowledge/rag-pipeline]].
