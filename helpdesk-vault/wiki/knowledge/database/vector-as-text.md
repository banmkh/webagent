---
type: knowledge
tags: [postgres, pgvector]
updated: 2026-07-16
status: current
sources: ["src/copilot/db.py"]
---

# No pgvector-python dependency

Rather than pull in the `pgvector` Python adapter, embeddings are passed as text. `format_vector`
(`db.py:112`) renders a list of floats as a pgvector literal `"[0.1,0.2,...]"` using
`repr(float(v))`, and every query binds it as a **plain string cast `::vector`** in SQL.

`repr` may emit scientific notation (`1e-05`) for tiny magnitudes — pgvector's literal parser
accepts it.

Back to [[wiki/knowledge/database]].
