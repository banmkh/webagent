---
type: history
tags: [history, delivery, roadmap, decision-log, worktrees]
updated: 2026-07-09
status: current
sources: ["FUTURE.md", "helpdesk-vault/plans/slice-1-agent-core.md", "helpdesk-vault/plans/sess-b-kb-rag.md", "helpdesk-vault/plans/sess-a2-preact-markdown.md", "helpdesk-vault/plans/sess-b2-eval-critic.md", "helpdesk-vault/plans/sess-a3-streaming-theming.md", "helpdesk-vault/plans/sess-b3-crawler-pgvector.md", "helpdesk-vault/plans/sess-b4-sse-crawl-intelligence.md", "helpdesk-vault/PROGRESS_REPORT.md"]
---

# Delivery Slices

**TL;DR:** The co-pilot was built as a foundational slice followed by four review-gated rounds, developed in parallel across three git worktrees (A = widget, B = backend, manager = glue/merges). Round 5 (LLM resilience, a classify fix, RBAC, URL triage) is queued. The `helpdesk-vault/plans/*.md` files are the raw per-slice layer; `FUTURE.md` is the living roadmap this page synthesizes.

## The delivery arc

### Slice 1 — agent core (`44a813b`)

The foundational agent: a compiled `StateGraph` singleton with a strict **plan ≠ dispatch** separation, a **server-authoritative** action registry, and a separate atomic **single-use** confirm entry point. Introduced the 3-tier sensitivity model (an `IntEnum` on each action). Shipped with 83 tests. Plan: `helpdesk-vault/plans/slice-1-agent-core.md`. See [[wiki/architecture/agent-graph]] and [[wiki/security/sensitivity-model]].

### Slice 1 (widget) → sess-a (merge `a9bcc22`)

The embeddable chat widget (`3547941`), then the true one-line `<script>` drop-in embed (`810632f`). See [[wiki/widget/embedding]].

### Slice 2 — knowledge base + RAG → sess-b (merge `9945991`)

A `knowledge/` package plus `retrieve` and `generate` nodes (`234f1f3`). The two-node split lets the agent **abstain before any LLM call** when retrieval is weak. Introduced fastembed bge-small and citations; grew the suite to 105 tests. Plan: `helpdesk-vault/plans/sess-b-kb-rag.md`. See [[wiki/knowledge/rag-pipeline]] and [[wiki/concepts/abstain-and-critic]].

### Round 2 — Preact/markdown (merge `048e874`) + critic loop (merge `25e6f5b`)

- **sess-a2** — React→`preact/compat` aliasing (a build-only swap, `cefc5cf`), the token-walking markdown renderer, citation dedupe, and a zero raw-HTML surface (`2027f55`). Plan: `helpdesk-vault/plans/sess-a2-preact-markdown.md`. See [[wiki/widget/rendering-and-theming]].
- **sess-b2** — the `evaluate` critic and `manager` nodes forming a bounded generate→evaluate→manager cycle, plus the `EVAL_*` config and per-role model selection (`a6b1268`, `9bf58ee`). Grew 107→144 tests and fixed a **critical** non-dict critic-JSON crash. Plan: `helpdesk-vault/plans/sess-b2-eval-critic.md`. See [[wiki/concepts/abstain-and-critic]] and [[wiki/llm/provider-and-models]].

### Round 3 — SSE client (merge `7a0bd0f`) + crawler/pgvector (merge `3617bd3`)

- **sess-a3** — the widget SSE `chatStream` and the pure `createSSEParser`, with the 404/405 fallback latch, plus theming via `safeColor` and CSS custom properties (`912b916`). Plan: `helpdesk-vault/plans/sess-a3-streaming-theming.md`. See [[wiki/widget/streaming-client]].
- **sess-b3** — the crawler and Postgres/pgvector persistence (`a36ca62`), with `DATABASE_URL` as the single switch, a `PgKnowledgeIndex` (HNSW) and a `PgPlanStore` (atomic SQL claim), and a robots→sitemap→BFS crawl that is SSRF fail-closed, disables redirects, enforces size caps, and upserts by content hash. 150+ tests against a live pgvector. Plan: `helpdesk-vault/plans/sess-b3-crawler-pgvector.md`. See [[wiki/knowledge/crawler]], [[wiki/knowledge/database]], [[wiki/security/ssrf-defense]].

### Round 4 — SSE backend + crawl intelligence (merge `95791f1`)

- **sess-b4** — the backend SSE endpoint (`7f31708`) sharing `_run_chat_and_persist` so the `result` event is byte-identical to `/v1/chat`; three drop-only deterministic offline crawl gates; observability fixes. Plan: `helpdesk-vault/plans/sess-b4-sse-crawl-intelligence.md`. The contract was amended for v1 answer-chunking (`efaf7a0`). See [[wiki/architecture/http-api]] and [[wiki/widget/streaming-client]].
- **Manager-shipped mid-round-4** (glue commits): the `/dashboard` monitor + crawl-run tracking (`c9c190f`), the direct-ingest API for SPA/private sites (`ede4e45`), the `CRAWL_ALLOW_PRIVATE` dev flag (`b9f0d3f`), deterministic crawl-scope globs + `{id}`-template collapse (`0cb921a`), and configurable `COPILOT_MAX_TOKENS` for free-tier keys (`615ee74`).
- Newest commits (`d724a19`, `bbefb1a`) mark B4 shipped and queue round-5 resilience work; `bbefb1a` also dropped a hardcoded critic `max_tokens=120`.

## Round 5 — queued

From `FUTURE.md`, the next round:

- **LLM call resilience** — retry + reasoning-exclude + safe-shape logging (in progress; the uncommitted `src/copilot/llm.py` retry policy and `tests/test_llm_retry.py` — retry 429/5xx/malformed, do **not** retry 402). See [[wiki/llm/failure-modes]].
- **Classify capability-question fix** — "Can I X?" must classify as a *question*, not a failed action attempt.
- **Signed host identity → RBAC.**
- **LLM batched URL triage** during crawls.

Further backlog (Round 5+): scheduled crawls, three-tier chat history, structured per-turn logging, rate limiting, an admin dashboard, multi-tenant hardening, a UI-automation fallback, DOM grounding, provider evolution, and widget polish.

## Decision log highlights

From `FUTURE.md`:

- **2026-07-01 — SSE contract pinned before implementation.** `helpdesk-vault/contracts/streaming-v1.md` was written and merged (`5912d35`) before either side coded against it; the `result` is authoritative over streamed tokens *because the critic may regenerate or abstain after tokens are sent*. See [[wiki/widget/streaming-client]].
- **2026-07-02 — round-3 model tiers** — per-role model selection so the critic can use a decorrelating family.
- **2026-07-02 — RBAC sequenced after B3.** Role verification needs a per-site signing secret that comes from B3's site registry, so RBAC was deliberately deferred to round 5.

## Worktree model

Development runs in three parallel git worktrees:

- **A** = widget (`widget/**`)
- **B** = backend
- **manager** = glue and merges (integrates A and B, ships cross-cutting fixes)

Each slice's plan lives in `helpdesk-vault/plans/<slice>.md` with a sibling `<slice>-reviews/` directory of reviewer reports — the append-only raw history layer. `FUTURE.md` is the living roadmap (Shipped / Round 5 queued / backlog / standing ops-debt / decision log). Standing ops-debt items include rotating the OpenRouter key, making docker-compose a clean clone→run story, and keeping `helpdesk-vault/contracts/` as the A↔B source of truth.

## Audience-facing artifact

`helpdesk-vault/PROGRESS_REPORT.md` (untracked) is a July-4 non-technical stakeholder status report — a narrative plus a mermaid pipeline diagram and a "current challenges" section (static crawler misses JS/SPA sites; UI-automation vs. dynamic interfaces; knowledge freshness). It is not a wiki page, but is noted here as the stakeholder-facing view of the same delivery arc.

## See also

- [[wiki/architecture/agent-graph]] — the graph shipped in slice 1
- [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/crawler]] · [[wiki/knowledge/database]] — slices 2–3
- [[wiki/concepts/abstain-and-critic]] — the round-2 critic loop
- [[wiki/widget/streaming-client]] — the round-3 SSE client and pinned contract
- [[wiki/llm/failure-modes]] — round-5 resilience work
- [[wiki/rules/wiki-maintenance]] — how the plans/contracts raw layer relates to the wiki
- [[overview]]
