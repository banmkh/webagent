---
type: knowledge
tags: [rag, retrieval, pgvector]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/pg_index.py"]
---

# Postgres retrieval — `PgKnowledgeIndex`

`PgKnowledgeIndex` (`pg_index.py:16`) implements the same `.retrieve` contract against pgvector.
Its `retrieve` (`pg_index.py:33`):

1. Returns `[]` immediately on a blank query.
2. Embeds the query and renders it as a pgvector literal via `db.format_vector`.
3. Runs one SQL query that **always JOINs `document`** to return `d.url` — the chunk's own
   `source` is only a relative path, and the citation needs the absolute URL:

   ```sql
   SELECT c.id, c.text, c.source, c.title, d.url,
          1 - (c.embedding <=> %s::vector) AS score
   FROM chunk c JOIN document d ON d.id = c.document_id
   [WHERE d.site_id = %s]
   ORDER BY c.embedding <=> %s::vector
   LIMIT %s
   ```

   `<=>` is cosine distance, so `1 - (…)` is cosine similarity — the **same score scale** as
   in-memory, so `min_score` means the same thing in both.
4. Drops any result with `score < min_score`; returns `Chunk(url=url or "")` with a float score.

The optional `site_id` (default `None`) is a **future multi-tenant** scoping hook; `None` retrieves
across all chunks. Connections are short-lived per query — LangGraph runs nodes in a threadpool
under `ainvoke`.

Back to [[wiki/knowledge/rag-pipeline]].
