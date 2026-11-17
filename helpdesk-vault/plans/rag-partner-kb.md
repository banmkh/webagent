---
type: plan
tags: [plan, rag, retrieval, multilingual, partner, multi-tenant, evaluation]
updated: 2026-11-18
status: draft — research done overnight 2026-11-18; numbers in §3 are measured, design in §5 awaits user approval
sources:
  - src/copilot/knowledge/chunker.py
  - src/copilot/knowledge/embedder.py
  - src/copilot/knowledge/pg_index.py
  - src/copilot/ingest.py
  - src/copilot/nodes/generate.py
  - demo/partner-help/ (fictional "Mây Fashion" help centre, 35 pages)
  - tests/golden/rag_vi_questions.json (125 questions)
  - bench-results/rag/ (local only: harness, runs, model cache)
---

# Plan: Partner Knowledge Base — RAG that a cooperating site can feed (`rag-partner-kb`)

**TL;DR.** When a website agrees to cooperate, WebAgent should hold that partner's own data, such as its help centre, policies and product facts, and answer its users from it. This is the "cooperation" end of the spectrum. The open-web extension is the other end, where there is no cooperation and the agent reads only the page.

The research on 2026-11-18 found that today's RAG stack is **not ready for Vietnamese partners**:
- The production retrieval (English `bge-small-en`, chunk body without its heading, H1-only junk chunks) finds the right passage in the top 4 for **49.6%** of Vietnamese questions.
- Measured fixes that cost no LLM money lift this to the high 80s or 90s (§3).

This plan has three parts:
1. **Retrieval quality**: multilingual embeddings, contextual headers, hybrid BM25 with diacritic folding, an optional reranker, query rewriting for follow-ups.
2. **Partner data plane**: tenant-scoped ingest, freshness, deletion, unanswered-question log.
3. **A rigorous, reproducible evaluation**: a Vietnamese golden set, an ablation table, end-to-end answer accuracy, and **cost per request**.

## 1. Where the stack is today (code-verified)

| Area | Today | Problem for a Vietnamese partner |
|---|---|---|
| Embedding | `BAAI/bge-small-en-v1.5`, 384-d, fastembed (`config.py:63`) | English-only model; the Vietnamese recall collapse is measured in §3 |
| What gets embedded | `chunk.text` only (`store.py:26`, `ingest.py:89`) | the `##` heading, which is often the question itself, and the page title are **dropped**. "Thông tin sản phẩm" of the blue and red shirt embed almost identically |
| Chunking | one chunk per `##`; the H1-only preamble becomes its own chunk | 35 of 139 chunks in the demo corpus are 10–30-character title stubs that compete for top-k |
| Chunk ids | `_slugify` keeps `[a-z0-9]` only | "Chính sách đổi trả" → `ch-nh-s-ch-i-tr`. Ids are unreadable, and collisions are only avoided by order-dependent suffixes |
| Query/passage prefixes | none (`embed()` for both) | e5-family models need `query:`/`passage:`; bge-small-en needs its query instruction |
| Lexical search | none | codes, numbers and no-diacritics queries ("phi ship noi thanh") are exactly where dense models are weak |
| Abstain floor | `KB_MIN_SCORE=0.3` cosine, global | the floor is model-specific: e5 cosines sit around 0.8 for everything, so a global floor is meaningless after a model switch |
| Generator context | `[section title]\ntext` (`generate.py:62`) | the same missing-page-title problem, at answer time |
| Multi-site | `KB_SITE_DOMAIN` env pins **one** site per deployment (`database/site-scoped-retrieval`) | not multi-tenant. The partner is chosen by operator env, not by the authenticated caller |
| Ingest auth | `/v1/admin/ingest` behind **one operator admin token**, any `domain` (`app.py:983`) | a partner cannot be given a credential that is scoped to its own site |
| Freshness / deletion | upsert-by-hash; no scheduled re-crawl; no partner-side delete or export | partners need "my data, my control" |
| Earlier experiment | LightRAG graph-RAG **lost** to baseline cosine on the 10-doc steam-clone corpus (answer accuracy 5/12 vs 8/12) — `wiki/knowledge/lightrag-experiment` | keep chunk retrieval; graph-RAG is not the lever at this corpus size |

## 2. Research basis

- **Contextual Retrieval** (Anthropic, 2024). Prepending chunk-specific context before embedding and BM25-indexing cut top-20 retrieval failures by 35% (embeddings) and 49% (with contextual BM25), and by 67% with reranking. These are vendor-reported numbers. We test the **zero-LLM variant** (page title + section heading) first, and the LLM-written context only if budget remains.
- **Hybrid search with RRF** (reciprocal rank fusion, k=60) is the standard way to fuse dense and lexical rankings. Postgres has no Vietnamese text-search configuration, so the lexical side uses the `simple` config over **diacritic-folded** tokens. This folding is also what rescues no-diacritics queries.
- **Vietnamese embeddings.**
  - VN-MTEB (EACL 2026 Findings, arXiv 2507.21500) benchmarks 18 models on 41 Vietnamese datasets. `bge-m3` leads several of its retrieval tasks over multilingual-e5-large.
  - `AITeamVN/Vietnamese_Embedding` (bge-m3 fine-tuned on about 300k Vietnamese triplets) self-reports Acc@1 0.727 vs 0.568 for bge-m3 on Zalo Legal 2021.
  - `AITeamVN/Vietnamese_Reranker` (from bge-reranker-v2-m3) self-reports Acc@1 0.794.
  - All of these are self-reported or translated benchmarks. **§3 re-measures them on our own corpus.**
- **RAG evaluation.** RAGAS (arXiv 2309.15217) defines faithfulness, answer relevance and context relevance; context precision and recall were added later. Our earlier LightRAG work showed an LLM judge can rate a non-answer a tie, so the primary answer metric stays **mechanical fact match**. An LLM judge is used only as a secondary signal and is spot-checked by hand.
- **Multi-tenant pgvector.**
  - Use row-level security (`FORCE ROW LEVEL SECURITY`, with SECURITY INVOKER search functions) as defence in depth under the app-level `site_id` filter.
  - With a filtered HNSW search, use pgvector's iterative scan or per-tenant partitions so a small tenant still gets k results.
  - "Relevance is not authorization": the tenant comes from the authenticated principal, never from the request body. This is the same rule as the IDOR invariant.

## 3. Measured results (2026-11-18, offline, $0)

Corpus: 35 pages / 139 product chunks, or 104 after dropping H1-only stubs. Golden set: 125 questions:

| Type | Count |
|---|---|
| fact | 40 |
| paraphrase | 25 |
| no-diacritics | 20 |
| confusable | 10 |
| multi-section | 10 |
| English | 5 |
| follow-up | 5 |
| out-of-scope (negatives) | 10 |

Metrics: Hit@1, **Hit@4** (the product's `KB_TOP_K`), Recall@4 and MRR over the 115 answerable questions; **neg-AUC** is how well the top score separates answerable questions from negatives (the abstain floor). Harness: `bench-results/rag/retrieval_bench.py`. It uses the product chunker, so the results transfer.

| config | Hit@4 | no-diacritics | English | paraphrase |
|---|---|---|---|---|
| production before (bge-small-en, body, stubs) | 0.496 | 0.55 | 0.60 | 0.24 |
| bge-small-en + header + instruction | 0.704 | — | — | — |
| multilingual-e5-small + header | 0.870 | 0.45 | 1.00 | 0.88 |
| bge-m3 (1024-d) + header | 0.913 | 0.55 | 1.00 | 0.96 |
| e5-small + header + BM25 on every query | 0.870 | 0.80 | **0.20** | 0.72 |
| **e5-small + header + routed BM25 (shipped)** | **0.930** | 0.80 | 1.00 | 0.88 |
| product code path, fastembed e5-small | **0.922** | 0.80 | 1.00 | 0.88 |

Full table, latency and findings: [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]]. Raw runs: `bench-results/rag/runs/` (local).
Shipped on `feature/rag-partner-kb`: `c467203` (page-aware chunks, prefixes, e5-small), `8c4fb04` (routed BM25), `42b2233` (procedure drafter), `7c75403` (billed cost per request).

## 4. End-to-end answers and cost per request

Setup:
- generator = the **product prompt** (`generate._build_messages`) and the product LLM client;
- the retrieval contexts are what each pipeline would show;
- metric: mechanical fact match (answer accuracy over answerable questions);
- negatives must abstain;
- **$ per request = OpenRouter billed `usage.cost`**.

Corpora: Mây Fashion (125 questions, k=4) and IUHCoder public pages (52 questions, k=6). "Legacy" means the production retrieval before 2026-11-18.

| model | corpus | legacy acc | new acc | new: false-abstain | negatives abstained (new) | $/request (new) | median latency |
|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash | Mây | 45.2% | **86.1%** | 10.4% | 100% | $0.000087 | 0.8 s |
| deepseek-v4.1-flash | IUHCoder | 47.7% | **90.9%** | 9.1% | 100% | $0.000235 | 0.8 s |
| qwen3.6-flash | Mây | 47.0% | **87.8%** | 7.8% | 80% | $0.000109 | 0.7 s |
| qwen3.6-flash | IUHCoder | 50.0% | **90.9%** | 9.1% | 100% | $0.000249 | 0.7 s |
| glm-5.3-flash | Mây | 45.2% | **86.1%** | 12.2% | 80% | $0.000102 | 1.8 s |
| glm-5.3-flash | IUHCoder | 52.3% | **88.6%** | 9.1% | 100% | $0.000221 | 1.8 s |

Reading:
- The retrieval fix roughly **doubles** the share of correctly answered questions for every model.
- The remaining errors are mostly false abstains: the extractive generator refuses whenever the context does not literally name the asked entity (e.g. "ship to Nghệ An" vs "đi tỉnh").
- Cost per request stays around $0.0001–0.0003.
- Raw rows: `bench-results/rag/runs/e2e/requests.jsonl` (local, one line per request with tokens and billed cost).

## 5. Design (for approval)

### R1: Retrieval quality (one PR; measured above)
- **Chunker:**
  - drop H1-only preamble chunks;
  - make `_slugify` Vietnamese-aware (`đ→d` plus NFD fold), so ids read `chinh-sach-doi-tra`;
  - each `Chunk` carries `doc_title`.
- **Embedded text = contextual header**: `"{doc_title} — {section}\n{text}"`. The generator's CONTEXT block uses the same header.
- **Embedder seam**:
  - `EMBED_MODEL` gains per-model query/passage prefixes;
  - the default moves to the winner of §3 under the 384-d constraint (**no schema change**);
  - a 1024-d option is documented behind a migration (`EMBED_DIM` becomes per-index, plus a re-embed CLI).
- **Hybrid**: a Postgres `tsvector('simple', fold(text))` column plus a GIN index, fused with RRF (k=60). The in-memory index gets the same logic, so tests stay pure.
- **Reranker**: optional (`KB_RERANK_MODEL`), top-20 → top-4. Ship it only if §3 shows a gain that is worth its CPU latency.
- **Abstain floor**: per-model and calibrated. `KB_MIN_SCORE` becomes a per-model default from §3's negative analysis, and the rerank score replaces cosine when a reranker is on.
- **Follow-ups**: a retrieval query that includes the last user turn (zero-LLM). An LLM rewrite only if the measurement justifies it.

### R2: Partner data plane (security-reviewed PR)
- **Tenancy from auth.**
  - A partner principal: site-scoped **partner API key**, hashed at rest, rotatable. It reuses the `principal.py` / `token_store.py` design from the extension plan PR1.
  - Retrieval and ingest take `site_id` from the principal, **never from the body**.
  - `KB_SITE_DOMAIN` remains only as a single-site fallback.
- **RLS defence in depth** on `document` and `chunk` (`site_id = current_setting('copilot.site_id')`). A cross-tenant test asserts a query under site A never returns site B rows, even with the app filter removed.
- **Ingest channels for a partner:**
  - (a) the existing crawl, robots-respecting;
  - (b) a direct push API scoped to the partner;
  - (c) a **structured feed**: product catalogue JSON/CSV and FAQ JSON. It is rendered to markdown sections with a `facts` table, so numbers survive chunking;
  - (d) a sitemap `lastmod` re-crawl scheduler.
- **Partner controls:**
  - list, delete and export their documents;
  - a retention setting;
  - PII scrub on ingest (phone, email, ID-number patterns become placeholders unless the partner whitelists them, as for a support hotline);
  - an audit log of ingest and deletes.
- **Unanswered-question log.** Abstained questions are aggregated (anonymised, de-duplicated, no user id) into a "câu hỏi chưa trả lời được" report. The partner sees which docs to add. This closes the loop between partner and assistant.
- **Citations**: every answer links to the partner page or section anchor it came from (`Chunk.url` + `#section`).

### R3: RAG ↔ actions (small; after UX1)
- A "how do I …" answer from the partner KB can offer the matching DOM-agent action, for example "Mở trang đổi trả giúp bạn?". The offer goes through the existing L1/L2 rules. It is never auto-executed.

## 6. Evaluation protocol for the thesis
1. **Retrieval ablation** (offline, $0): §3 table, plus the same table on a second, real corpus (IUHCoder public pages, crawled politely, kept local).
2. **End-to-end answer accuracy** for the baseline vs the improved stack:
   - 3 generator models;
   - mechanical fact match;
   - negatives must abstain;
   - **USD per request** from OpenRouter's billed `usage.cost` (commit `7c75403`).
3. **Cooperation spectrum** (the thesis figure): answer accuracy with no KB (page only) → crawled public pages → partner-provided docs and structured feed.
4. Every run logs `run_id`, git sha, model, tokens and cost per request (local `bench-results/`).

## 7. Open questions (to ask the user)
1. Should the 1024-d model become the default if it wins clearly, even though that needs a schema migration and about 4× the vector storage? Or should the default stay at 384-d?
2. Ship the reranker by default (more CPU latency per question), or keep it opt-in?
3. R2 order relative to UX1–UX3 and extension PR1. Both R2 and extension PR1 introduce `principal.py`, so do them together, or do R2 first?
