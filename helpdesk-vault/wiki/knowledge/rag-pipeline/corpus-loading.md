---
type: knowledge
tags: [rag, corpus, security]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/loader.py"]
---

# Loading the local corpus

`load_corpus` (`loader.py:13`) globs `**/*.md` and `**/*.txt` under `KNOWLEDGE_DIR` (default
`helpdesk-vault/knowledge`), sorted by relative path for deterministic order. A missing directory
returns `[]`.

Each file is subjected to a **containment guard**: `resolve().is_relative_to(root)` — a symlink
escaping the root is skipped, not read. The `source` recorded on every chunk is the **relative**
path, never absolute, so no filesystem layout leaks into a chunk or a citation.

Back to [[wiki/knowledge/rag-pipeline]].
