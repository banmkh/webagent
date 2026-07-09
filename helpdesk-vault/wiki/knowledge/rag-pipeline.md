---
type: knowledge
tags: [rag, retrieval, embeddings, chunking, pgvector, abstain]
updated: 2026-07-09
status: current
sources: ["src/copilot/knowledge/chunker.py", "src/copilot/knowledge/embedder.py", "src/copilot/knowledge/store.py", "src/copilot/knowledge/retriever.py", "src/copilot/knowledge/pg_index.py", "src/copilot/knowledge/index.py", "src/copilot/knowledge/loader.py", "src/copilot/knowledge/__init__.py"]
---

# RAG Pipeline — chunk, embed, store, retrieve

**TL;DR:** The knowledge base turns markdown into deterministic per-heading chunks,
embeds them once with a local `bge-small-en-v1.5` model (384 dims), and serves cosine
top-K retrieval through one `KnowledgeIndex` Protocol with two interchangeable backends —
an in-memory numpy matrix for dev/tests and `PgKnowledgeIndex` (pgvector) for real
deployments. Retrieval enforces a `KB_MIN_SCORE` floor; empty or below-floor results make
the agent [[wiki/concepts/abstain-and-critic|abstain]] **in code, before any LLM call**.

The whole subsystem lives under `src/copilot/knowledge/` and is consumed by two graph
nodes: `retrieve_node` (deterministic top-K) and `generate_node` (extractive QA over the
retrieved chunks). See [[wiki/architecture/agent-graph]].

## 1. Chunking — one chunk per `##` section

`chunk_markdown(text, source)` (`src/copilot/knowledge/chunker.py:93`) splits a markdown
document into one `Chunk` per `##` heading section. There is **no sliding token window**:
heading-based boundaries keep chunk identity — and therefore retrieval top-K ordering —
reproducible across runs.

Step by step:

1. **Split on `^##\s+`.** Lines are walked; each `## Heading` opens a new section. Content
   *before* the first `##` becomes an intro chunk, titled from a leading `# H1` if present,
   else the source filename (`chunker.py:121`).
2. **Skip empty sections.** A section whose body is whitespace-only is dropped
   (`chunker.py:119`).
3. **Compute a base id** `f"{source}#{heading_slug}"` where `_slugify` (`chunker.py:30`)
   lowercases, collapses non-alphanumerics to `-`, and falls back to `"section"` for an
   empty slug.
4. **Split oversized sections** with `_split_body` (see below).
5. **Disambiguate ids.** A `seen_ids` counter turns repeated headings *and* multiple split
   pieces of one section into `base`, `base-2`, `base-3`… so every `Chunk.id` is unique
   (`chunker.py:130`). Order = position within the file.

### `_split_body` — greedy pack + tail merge

`_split_body` (`chunker.py:58`) keeps a normal section as a single chunk but sub-splits any
section over `MAX_CHUNK_CHARS` (2500, `chunker.py:15`) so a heading-less page can't collapse
into one giant low-precision chunk:

- A body `<= MAX_CHUNK_CHARS` is returned unchanged as `[body]` — normal sections keep their
  exact single-chunk identity.
- Otherwise the body is split on blank lines (`\n\s*\n`). Each paragraph that alone exceeds
  the cap is first sub-split by `_wrap_oversized`.
- The paragraph units are then **greedily packed** back together with `\n\n` joins, opening a
  new piece whenever adding the next unit would exceed the cap.
- **Tail merge:** if there are `>= 2` pieces and the last is under `MIN_TAIL_CHARS` (200,
  `chunker.py:18`), it is merged into the previous piece. This may nudge one piece slightly
  over the cap — a deliberate trade to avoid a useless sub-200-char dangling chunk.

### `_wrap_oversized` — hard slice guarantee

`_wrap_oversized` (`chunker.py:35`) handles a single paragraph with no blank-line break that
still exceeds the cap. It packs on whitespace boundaries; a pathological single token longer
than the cap is **hard-sliced** into `[:MAX_CHUNK_CHARS]` windows so the `<= cap` guarantee
holds unconditionally.

### The `Chunk` dataclass

`Chunk` (`chunker.py:21`) is a frozen dataclass: `id`, `text`, `source`, `title`, and
`url=""`. `url` is the **absolute page URL** for crawled/ingested content and `""` for the
local file corpus — it is what a citation links to. `source` is always a repo-relative path
(never absolute), so retrieval never leaks a filesystem layout.

## 2. Embedding — fastembed, lazy, behind a Protocol

`Embedder` (`src/copilot/knowledge/embedder.py:12`) is a one-method Protocol:
`embed(texts) -> list[list[float]]`. The production implementation, `FastEmbedEmbedder`
(`embedder.py:17`), wraps `fastembed` with the default model `BAAI/bge-small-en-v1.5`
(`EMBED_MODEL`), producing **384-dimensional** vectors.

The `fastembed` import happens **lazily in the constructor**, not at module scope — there is
no module-level `import fastembed` anywhere. A missing dependency raises a `RuntimeError`
pointing at the `copilot[embeddings]` extra rather than an opaque `ImportError`. This keeps
the base package (and the offline test suite, which injects a fake `Embedder`) free of the ML
runtime.

The 384 dimension is pinned in two places that must move together: `EMBED_DIM = 384`
(`src/copilot/db.py:20`) and `vector(384)` in the schema. Changing to a different-dimension
model requires migrating both — see [[wiki/knowledge/database]].

## 3. Storage + retrieval — two backends, one contract

### In-memory: `KnowledgeStore` + `Retriever`

`KnowledgeStore` (`src/copilot/knowledge/store.py:13`) is the dev/test backend:

- `build` (`store.py:19`) embeds every chunk **once**, stacks the vectors into a matrix, and
  **L2-normalizes** each row (a zero-norm row is divided by 1.0 to avoid NaN). An empty
  corpus yields a `zeros((0,0))` matrix.
- `search` (`store.py:32`) normalizes the query vector, computes `scores = matrix @ query_vec`
  (cosine similarity, since both sides are unit-normalized), and returns the top-K by
  `argsort(-scores)[:k]`. An empty or zero-norm query returns `[]`.

`Retriever` (`src/copilot/knowledge/retriever.py:7`) wraps a store and applies the score floor:
`retrieve` (`retriever.py:13`) keeps only results with `score >= min_score`.

### Postgres: `PgKnowledgeIndex`

`PgKnowledgeIndex` (`src/copilot/knowledge/pg_index.py:16`) implements the same `.retrieve`
contract against pgvector. Its `retrieve` (`pg_index.py:33`):

1. Returns `[]` immediately on a blank query.
2. Embeds the query and renders it as a pgvector literal via `db.format_vector`.
3. Runs one SQL query that **always JOINs `document`** so it can return `d.url` — the chunk's
   own `source` is only a relative path, and the citation needs the absolute URL:

   ```sql
   SELECT c.id, c.text, c.source, c.title, d.url,
          1 - (c.embedding <=> %s::vector) AS score
   FROM chunk c JOIN document d ON d.id = c.document_id
   [WHERE d.site_id = %s]
   ORDER BY c.embedding <=> %s::vector
   LIMIT %s
   ```

   `<=>` is pgvector's cosine distance, so `1 - (…)` is cosine similarity — the **same score
   scale** as the in-memory backend, so the `min_score` floor means the same thing in both.
4. Drops any result with `score < min_score` and returns `Chunk(url=url or "")` with a float
   score.

The optional `site_id` (constructor arg, default `None`) is a **future multi-tenant** scoping
hook; with `None` it retrieves across all chunks. Connections are short-lived per query —
appropriate because LangGraph runs nodes in a threadpool under `ainvoke`.

### The singleton switch

`KnowledgeIndex` (`src/copilot/knowledge/index.py:21`) is the Protocol both backends satisfy:
`.retrieve(query) -> list[(Chunk, float)]`. `init_knowledge_index` (`index.py:31`) is called
**once** at app lifespan startup and **branches on `DATABASE_URL`**:

- `DATABASE_URL` set → `PgKnowledgeIndex`.
- Empty → `load_corpus` → `KnowledgeStore.build` → `Retriever` (in-memory).

It accepts an injected `Embedder` or constructs a `FastEmbedEmbedder`. `get_knowledge_index`
(`index.py:55`) is the accessor and raises `RuntimeError` if called before init; `reset`
(`index.py:62`) is a test helper. This is the same `DATABASE_URL` switch that selects the plan
store backend — see [[wiki/knowledge/database]].

## 4. Loading the local corpus

`load_corpus` (`src/copilot/knowledge/loader.py:13`) globs `**/*.md` and `**/*.txt` under
`KNOWLEDGE_DIR` (default `helpdesk-vault/knowledge`), sorted by relative path for deterministic order.
A missing directory returns `[]`. Each file is subjected to a **containment guard**:
`resolve().is_relative_to(root)` — a symlink escaping the root is skipped, not read. The
`source` recorded on every chunk is the **relative** path, never absolute, so no filesystem
layout leaks into a chunk or a citation.

## 5. How the graph consumes retrieval, and abstention

`knowledge/__init__.py` re-exports the public surface and defines `ABSTAIN_ANSWER`
(`__init__.py:20`):

> "I don't have enough information in the knowledge base to answer that. Please contact
> support for help."

This exact string is returned in two cases: (a) `retrieve_node` gets an empty or
entirely-below-`KB_MIN_SCORE` result set and abstains **before any LLM call**, and (b)
`generate_node` runs but emits the `<ABSTAIN>` sentinel because the retrieved context can't
answer. Because retrieval abstains deterministically, an **empty corpus produces an *answered*
abstain** — not a `needs_clarification` — which is a key diagnostic when triaging
[[wiki/llm/failure-modes]].

Relevant env knobs (full list in [[wiki/ops/configuration]]):

| Env | Default | Meaning |
|-----|---------|---------|
| `KNOWLEDGE_DIR` | `helpdesk-vault/knowledge` | Local corpus root (in-memory backend) |
| `KB_TOP_K` | `4` | Chunks returned per query |
| `KB_MIN_SCORE` | `0.3` | Cosine floor; below-floor results dropped → abstain |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | fastembed model (384 dims) |
| `KB_SOURCE_BASE_URL` | `""` | Prefix for building citation URLs from local sources |
| `DATABASE_URL` | `""` | Empty → in-memory; set → `PgKnowledgeIndex` |

## See also

- [[wiki/concepts/abstain-and-critic]] — the two-layer abstain and the bounded critic loop
- [[wiki/knowledge/crawler]] — how documents get into the corpus in the first place
- [[wiki/knowledge/database]] — the pgvector schema, `EMBED_DIM`, and the store switch
- [[wiki/architecture/agent-graph]] — `retrieve` and `generate` nodes
- [[wiki/ops/configuration]] — every `KB_*` / `EMBED_*` env var
- [[overview]]
