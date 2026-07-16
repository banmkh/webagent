---
type: knowledge
tags: [rag, chunking]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/chunker.py"]
---

# `_split_body` — greedy pack + tail merge

`_split_body` (`chunker.py:58`) keeps a normal section as one chunk but sub-splits any section over
`MAX_CHUNK_CHARS` (2500, `chunker.py:15`) so a heading-less page can't collapse into one giant
low-precision chunk:

- A body `<= MAX_CHUNK_CHARS` returns unchanged as `[body]` — normal sections keep exact identity.
- Otherwise split on blank lines (`\n\s*\n`); a paragraph over the cap is first sub-split by
  `_wrap_oversized` (see [[wiki/knowledge/rag-pipeline/chunk-wrap-oversized]]).
- Units are **greedily packed** back with `\n\n` joins, opening a new piece when the next unit would
  exceed the cap.
- **Tail merge:** if `>= 2` pieces and the last is under `MIN_TAIL_CHARS` (200, `chunker.py:18`), it
  merges into the previous — a deliberate trade to avoid a useless sub-200-char dangling chunk, even
  if it nudges that piece slightly over the cap.

Back to [[wiki/knowledge/rag-pipeline]].
