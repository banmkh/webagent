---
type: overview
tags: [overview, synthesis, architecture, security, rag, widget, ops]
updated: 2026-07-09
status: current
---

# Co-pilot — System Overview

**TL;DR:** An embeddable AI co-pilot widget that drops onto a host website and does two things safely: grounded, cited Q&A over a knowledge base, and security-gated execution of host actions. Everything that matters — sensitivity levels, identifiers, outbound HTTP — is server-authoritative; the widget and the LLM are treated as untrusted. This page is the end-to-end synthesis; every subsystem below links to its detailed page.

## What it is

The product is a single embeddable widget (a Preact chat panel in a Shadow DOM) plus a FastAPI + LangGraph backend. A host site adds one `<script>` tag (or imports an npm module) and gets a co-pilot that answers questions from that site's own help content **with citations**, and — when asked to *do* something — executes registered actions under a three-tier risk model, confirming or verifying anything that mutates state. When it cannot ground an answer, it says so rather than hallucinating. See [[wiki/widget/embedding]] and [[wiki/architecture/agent-graph]].

## Request lifecycle, end to end

A turn starts in the browser: the widget captures an untrusted host context (page URL + anonymous session id) and POSTs to `/v1/chat` or `/v1/chat/stream` ([[wiki/widget/embedding]], [[wiki/architecture/http-api]]). Both endpoints run the same graph through `_run_chat_and_persist`, so their result is byte-identical.

Inside the backend, one process-wide compiled LangGraph `StateGraph` of nine nodes handles the turn ([[wiki/architecture/agent-graph]]). The **classify** node makes a single LLM call that routes the turn into one of three lanes:

- **Question path.** `retrieve` does deterministic top-K retrieval over the KB; if nothing clears the `KB_MIN_SCORE` floor it **abstains in code, before any LLM call**. Otherwise `generate` does strict extractive QA (emitting `<ABSTAIN>` if the context can't answer), and an optional `evaluate` → `manager` critic loop scores the draft and decides send / regenerate / abstain. The loop is bounded because the manager owns and increments the attempt counter — not by any recursion limit. The result is an `answered` turn (a real answer or a polite abstain). See [[wiki/knowledge/rag-pipeline]] and [[wiki/concepts/abstain-and-critic]].
- **Action path.** `build_plan` validates the classified action against the server-owned registry and looks up its fixed sensitivity — it **never dispatches**. `guard` maps that level to a route: L1 → `execute` immediately, L2 → `needs_confirmation`, L3 → `needs_verification`. L2/L3 plans are persisted single-use and surfaced to the user; the second step runs through the separate, non-graph `run_confirm` entry point at `POST /v1/confirm/{plan_id}`. See [[wiki/concepts/actions-and-adapters]] and [[wiki/security/guardrails]].
- **Outlier path.** A request that maps to neither goes straight to `respond` as `needs_clarification` — a *routing* outcome, deliberately distinct from an answered-abstain, which is a *knowledge-coverage* outcome. Conflating the two hides bugs. See [[wiki/concepts/abstain-and-critic]].

Every path exits through the single `respond` node, which assembles one of seven `AgentResult` statuses. The wire contract is emitted sparsely — falsy fields are omitted — and the three internal `eval*` state keys are never serialized to the client. See [[wiki/architecture/state-and-results]].

For streaming, the reference backend's LLM client is non-streaming and the critic must finish before an answer is authoritative, so the graph runs to completion and the finished answer is re-chunked into `token` events for a streamed feel; exactly one authoritative `result` event (or one `error`) closes the stream. The widget renders tokens live but always treats `result` as authoritative, discarding the assembled tokens. The whole handshake is pinned in `contracts/streaming-v1.md`. See [[wiki/widget/streaming-client]].

## How knowledge gets in

The KB is fed three ways, all converging on the same chunk → embed → upsert sink ([[wiki/knowledge/rag-pipeline]], [[wiki/knowledge/crawler]]):

- **Crawler** — turns a public help site into chunks through discover (robots → sitemap → BFS) → fetch → extract → gate → chunk → embed → upsert, guarded at three points (a pre-fetch URL lexicon, a post-fetch content-quality gate, and a zero-API-cost knowledge-centroid gate). Every gate is drop-only and every post-fetch gate fails neutral.
- **Direct ingest** — a trusted host POSTs real page text (for JS/SPA or private sites the crawler can't reach), through the same sink but with no gates.
- **Seed corpus** — the local `knowledge/` markdown, loaded by the in-memory backend at startup.

Text is embedded once with a local `bge-small-en-v1.5` model (384 dims) and stored either in an in-memory numpy matrix or in pgvector with an HNSW index. `DATABASE_URL` is the single switch that flips both retrieval and the plan store between in-memory and Postgres. See [[wiki/knowledge/database]].

## Security philosophy

The design assumption is that the widget, the page it sits on, the LLM's output, and any crawled content are all **untrusted**. Safety comes from making the server authoritative over everything that carries risk ([[wiki/security/guardrails]], [[wiki/security/sensitivity-model]]):

- **Sensitivity is server-owned.** Each action's L1/L2/L3 level is a fixed registry property; the classify prompt forbids the model from ever emitting a `sensitivity`, `risk`, or `*_id` field. The level is always read from the registry, never from model output.
- **Identifiers never come from the LLM.** Actions accept only an allow-listed set of args, IDOR-shaped keys are rejected, and the acting user is injected server-side from a trusted context — so the co-pilot can only ever act on the current user.
- **HTTP calls are re-derived, plans are single-use.** The stored plan never holds method/path/body; the actual `HTTPCall` is rebuilt from the registry at dispatch. A staged plan is claimed atomically exactly once, and L3 verification runs *before* the claim so a failed verify is retryable.
- **SSRF is fail-closed.** The crawler fetches attacker-influenced URLs, so an SSRF guard allows only http/https, re-resolves the host on every fetch (defeating DNS rebinding), rejects any private/reserved IP, and disables redirects. See [[wiki/security/ssrf-defense]].
- **The widget's surface is locked down.** Markdown is rendered by walking the `marked` lexer into JSX — never `innerHTML`; raw HTML renders as escaped text, `<img>` is never emitted, and link/color inputs pass allowlists. See [[wiki/widget/rendering-and-theming]].

A companion discipline runs throughout: **never log secrets** — errors are logged by exception type only, because a message body can embed a DSN, an API key, or prompt fragments. See [[wiki/llm/failure-modes]].

## The LLM seam

All model calls go through one thin module — the OpenAI `AsyncOpenAI` SDK pointed at OpenRouter's `base_url` — so the app speaks a standard chat-completions API while OpenRouter brokers the underlying provider. Each role (answerer / classifier / critic) can route to a different model, letting the critic run on a decorrelating family. Output is capped by `COPILOT_MAX_TOKENS` so unfunded keys still work, and a bounded 3-attempt retry covers transient faults (429/5xx/connection/malformed) but never a deterministic 402/401. Running on free-tier keys surfaced a real, documented catalog of failure modes. See [[wiki/llm/provider-and-models]] and [[wiki/llm/failure-modes]].

## Ops story

CI is docker-first: a two-stage Dockerfile bakes the ONNX embedding model into the image and runs the full pytest suite inside the builder stage, so **a built image is a passed test run** — a broken test fails the build. The runtime stage is non-root, health-checked, and single-worker on purpose (the in-memory plan store is single-process; worker count can rise once `DATABASE_URL` backs it with an atomic SQL claim). A single `docker-compose.yml` wires the co-pilot to a `pgvector/pgvector:pg16` database with an initdb schema mount. Configuration is ~30 environment variables with safe defaults. See [[wiki/ops/docker-and-ci]], [[wiki/ops/testing]], and [[wiki/ops/configuration]].

## Current status

The co-pilot was built as a foundational slice plus four review-gated rounds, developed across three git worktrees (A = widget, B = backend, manager = glue/merges). Shipped: slice 1 (agent core), round 1 (widget + KB/RAG), round 2 (Preact/markdown + critic loop), round 3 (SSE client + crawler/pgvector), and round 4 (backend SSE + crawl intelligence). **Round 5 (LLM resilience) is queued** — its retry policy in `src/copilot/llm.py` (and `tests/test_llm_retry.py`) is currently on disk **uncommitted**, alongside a queued classify capability-question fix, signed-host RBAC, and LLM batched URL triage. See [[wiki/history/slices]].

## See also

- [[wiki/architecture/agent-graph]] — the nine-node graph the whole lifecycle runs through
- [[wiki/security/guardrails]] — the consolidated invariant set behind the security philosophy
- [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/crawler]] — how knowledge gets in and out
- [[wiki/widget/streaming-client]] — the widget↔backend handshake
- [[wiki/history/slices]] — the delivery arc and what's queued
- [[index]] — the full catalog of wiki pages
