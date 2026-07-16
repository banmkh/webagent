---
type: knowledge
tags: [rag, chunking, citations]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/chunker.py"]
---

# The `Chunk` dataclass

`Chunk` (`chunker.py:21`) is a frozen dataclass with fields: `id`, `text`, `source`, `title`,
and `url=""`.

- `url` is the **absolute page URL** for crawled/ingested content and `""` for the local file
  corpus — it is what a citation links to.
- `source` is **always a repo-relative path** (never absolute), so retrieval never leaks a
  filesystem layout into a chunk or a citation.

Back to [[wiki/knowledge/rag-pipeline]].
