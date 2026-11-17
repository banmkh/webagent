---
type: knowledge
tags: [rag, retrieval, multilingual, vietnamese, bm25, embeddings, evaluation]
updated: 2026-11-18
status: current
sources: ["src/copilot/knowledge/chunker.py", "src/copilot/knowledge/embedder.py", "src/copilot/knowledge/store.py", "src/copilot/nodes/retrieve.py", "demo/partner-help/", "tests/golden/rag_vi_questions.json", "tests/test_knowledge_context.py"]
---

# Vietnamese / non-English retrieval (2026-11-18)

**TL;DR:** On a Vietnamese partner help centre, the production retrieval found the right section in the top 4 for only **49.6%** of questions. Four changes, all measured offline at $0, lift the product path to **92.2%** with `intfloat/multilingual-e5-small`, which keeps 384 dimensions so there is no schema change. With the English default model it reaches **73.0%**:
- **page-aware chunks**;
- **no title-stub chunks**;
- **role-prefixed embeddings**;
- **diacritic-aware BM25 routing**.

Plan and the full ablation: [[plans/rag-partner-kb]].

## What changed (code)
- **`Chunk.doc_title`** carries the page's `#` title (`chunker.py`). `contextual_text()` is `"Page — Section\nbody"`. That text is what gets embedded (store, ingest, crawler) and what the generator and citations show (`display_title()` in `retrieve.py`).
  - Why: sections such as "Thông tin sản phẩm" repeat across pages, and two products embedded almost identically.
- **H1-only preambles are dropped.** In the demo corpus, 35 of 139 chunks were 10–30-character title stubs that competed for top-K.
  - A preamble with real content is kept.
  - Crawled and ingested pages fill `doc_title` from `<title>` (`with_doc_title`).
- **Vietnamese-aware slugs**: `fold_diacritics` turns "Chính sách đổi trả" into `chinh-sach-doi-tra`.
- **Role prefixes** (`MODEL_PREFIXES`, `embed_query` / `embed_passages`):
  - e5 uses `query: ` / `passage: `;
  - BGE-en uses its query instruction;
  - other embedders fall back to plain `embed()`.
- **`multilingual-e5-small` is registered from its ONNX export** (fastembed `add_custom_model`). It is verified identical to sentence-transformers (cosine 1.0).
- **Diacritic-aware routing** (`KnowledgeStore.is_unaccented_vietnamese`). An ASCII query whose words mostly exist in the diacritic-folded corpus, with at least one existing only when folded, gets a folded-token BM25 ranking fused in (reciprocal-rank fusion, k=60). Returned scores stay cosine.
  - ⚠️ The Postgres index is still dense-only (follow-up in [[plans/rag-partner-kb]] R1).
- The **default `EMBED_MODEL` is unchanged** (`bge-small-en`). Switching a Postgres corpus to another model needs a forced re-crawl or re-ingest, because the old vectors have the same dimension and would match silently but meaninglessly (`.env.example`).

## Measurements
Setup:
- golden set of 125 questions over 35 pages, by type: fact 40, paraphrase 25, no-diacritics 20, confusable 10, multi-section 10, English 5, follow-up 5, negatives 10;
- harness `bench-results/rag/retrieval_bench.py` (local), which uses the product chunker;
- metric: Hit@4 over the 115 answerable questions.

| Configuration | Hit@4 | No-diacritics | English | Paraphrase |
|---|---|---|---|---|
| production before (bge-small-en, body only, stubs kept) | 0.496 | 0.55 | 0.60 | 0.24 |
| bge-small-en + contextual header + instruction | 0.704 | — | — | — |
| multilingual-MiniLM-L12 + header | 0.748 | — | — | — |
| multilingual-e5-small + header | 0.870 | 0.45 | 1.00 | 0.88 |
| multilingual-e5-base + header | 0.852 | — | — | — |
| Vietnamese_Embedding (1024-d) + header | 0.870 | 0.40 | 1.00 | 0.92 |
| bge-m3 (1024-d) + header | 0.913 | 0.55 | 1.00 | 0.96 |
| e5-small + header + BM25 on **every** query | 0.870 | 0.80 | **0.20** | 0.72 |
| **e5-small + header + routed BM25** | **0.930** | 0.80 | 1.00 | 0.88 |
| product code path, fastembed e5-small (routing on) | **0.922** | 0.80 | 1.00 | 0.88 |
| product code path, fastembed bge-small-en (routing on) | 0.730 | 1.00 | 0.60 | 0.40 |

Per-query embedding cost on CPU:

| Model | ms per query |
|---|---|
| e5-small | ≈8 |
| e5-base | ≈24 |
| Vietnamese_Embedding | ≈150 |
| bge-m3 | ≈300 |

Qwen3-Embedding-0.6B stalled on CPU and was dropped.

**Findings:**
- No dense model handles Vietnamese typed without diacritics: all scored 0.40–0.55.
- Lexical matching on folded tokens fixes it, but only when routed. Applied blindly, BM25 collapses English (0.20).
- The score floor is model-specific. e5 cosines sit at 0.8–0.9 for everything (negatives max 0.895 vs positives p10 0.826), so `KB_MIN_SCORE=0.3` never fires. Abstention then rests on the generator's `<ABSTAIN>`.
- On crawled forum-style pages, many tiny sections from one post split the answer. For example, the date and the room of a contest sat at ranks 1 and 5. `KB_TOP_K=6` fixed the demo; sibling-section expansion is the proper fix (open).

Back to [[wiki/knowledge/rag-pipeline]].
