# Co-pilot Wiki — Catalog

This wiki is the backbone of the co-pilot project: an LLM-maintained, compounding synthesis layer over the code and raw docs, built on the Karpathy [llm-wiki](https://github.com/karpathy) pattern. Humans read it; the LLM writes and maintains all of it. **Every project change must update the wiki in the same session/PR** — a change without its wiki sync is incomplete (see [[wiki/rules/wiki-maintenance]]).

Start with the two synthesis files, then drill into a section:

- [[overview]] — end-to-end synthesis of the whole system, read this first
- [[log]] — append-only record of ingests / updates / queries / lints

## Architecture

- [[wiki/architecture/agent-graph|Agent Graph]] — every chat turn runs one compiled LangGraph of nine nodes; a turn is routed into action / question / outlier, and questions may loop through a manager-bounded critic cycle.
- [[wiki/architecture/state-and-results|State and Results]] — `CopilotState` is the TypedDict every node shares; three internal `eval*` keys never reach the client, and `AgentResult.to_dict` emits one of seven statuses sparsely.
- [[wiki/architecture/http-api|HTTP API]] — the FastAPI surface: public health, three service-token chat endpoints, and a fail-closed admin token surface for crawl / ingest / observability, all sharing one error envelope.

## Security

- [[wiki/security/sensitivity-model|Sensitivity Model]] — every action carries a fixed, server-authoritative L1/L2/L3 level the LLM can never set or downgrade; L3 hard-refuses in production without a real verifier.
- [[wiki/security/guardrails|Guardrails]] — the consolidated "never do X" invariant set: no LLM-supplied identifiers, HTTPCall re-derived at dispatch, single-use plan claim, verify-before-claim, no tool schema in QA prompts, no secrets in logs.
- [[wiki/security/ssrf-defense|SSRF Defense]] — the crawler can only reach public hosts: http/https only, re-resolve every fetch, reject any private/reserved IP, redirects disabled, fail-closed on the unparseable.

## Knowledge

- [[wiki/knowledge/rag-pipeline|RAG Pipeline]] — markdown → per-heading chunks → local bge-small embeddings (384 dims) → cosine top-K through one `KnowledgeIndex` Protocol with in-memory and pgvector backends; a score floor drives in-code abstention.
- [[wiki/knowledge/crawler|Crawler]] — turns a public help site into KB chunks via discover → fetch → extract → gate → chunk → embed → upsert, guarded by three drop-only gates; a separate direct-ingest path handles SPA/private sites.
- [[wiki/knowledge/database|Database]] — one pgvector Postgres backs the knowledge index, crawler, and single-use plan store; five tables, HNSW vector index, `DATABASE_URL` as the single in-memory/Postgres switch.

## LLM

- [[wiki/llm/provider-and-models|Provider & Models]] — all model calls go through one module (OpenAI SDK pointed at OpenRouter); each role can route to a different model, output is capped for unfunded keys, and a bounded retry never retries a 402/401.
- [[wiki/llm/failure-modes|Failure Modes]] — the observed OpenRouter free-tier failure catalog (shrinking 402 ceiling, 50/day cap, flaky routes) mapped to downstream symptoms and shipped/queued defenses.

## Widget

- [[wiki/widget/embedding|Embedding]] — the widget mounts as an npm library or a drop-in `<script>` tag; both converge on one mount function, isolate the UI in a Shadow DOM, and capture an untrusted host context.
- [[wiki/widget/streaming-client|Streaming Client]] — the `ApiClient` streams answers over SSE with a pure parser and a session-scoped plain-POST fallback; a reducer drives the UI where the final `result` is always authoritative over streamed tokens.
- [[wiki/widget/rendering-and-theming|Rendering & Theming]] — one view per `AgentResult` status, a hand-rolled markdown renderer that escapes raw HTML and blocks `<img>`, URL/color allowlists, and a single validated accent color — the widget's XSS invariant set.

## Concepts

- [[wiki/concepts/actions-and-adapters|Actions and Adapters]] — an action is a server-owned capability with a fixed sensitivity and an arg allow-list; an adapter runs the built call. Deliberately not MCP; the catalog is now host-declared with a demo fallback.
- [[wiki/concepts/host-actions|Host Actions]] — any embedding site declares its own actions in a trusted deploy-time JSON manifest (not page-declared), and the co-pilot executes them as the user by forwarding the real host-session token; generic IDOR guard and server-owned sensitivity hold for every declared action.
- [[wiki/concepts/site-profile|Site Profile]] — operator-authored, framing-only text (loaded like the manifest) tailors the classify + answer prompts per embedding site; rendered framing-first / invariants-last so it can never override a rule, with a byte-for-byte default that keeps unconfigured deployments unchanged. Single-tenant.
- [[wiki/concepts/abstain-and-critic|Abstain and the Critic Loop]] — the co-pilot abstains in two layers (a retrieval-score floor before any LLM call, then a generation `<ABSTAIN>` sentinel) and second-guesses answers with a manager-bounded critic loop.

## Ops

- [[wiki/ops/docker-and-ci|Docker & CI]] — a two-stage Dockerfile bakes the ONNX embedder and runs pytest in the builder, so a built image is a passed CI gate; single-worker runtime, pgvector compose service with an initdb schema mount.
- [[wiki/ops/configuration|Configuration]] — the ~30 environment variables grouped by concern (LLM, auth/security, knowledge, eval, crawl, database), with the production-critical ones called out.
- [[wiki/ops/testing|Testing]] — docker-first CI runs the offline backend suite (fake embedder + prompt-dispatching LLM mocks) inside the builder; a parallel Vitest suite covers the widget.

## History

- [[wiki/history/slices|Delivery Slices]] — the delivery arc: a foundational slice plus four review-gated rounds across three git worktrees, with round 5 (LLM resilience) queued; the decision log and worktree model.

## Rules

- [[wiki/rules/wiki-maintenance|Wiki Maintenance]] — project law: the three layers (raw sources → wiki → schema), page conventions, and the update / query / lint workflows that keep the wiki current.

## Raw layer (not wiki)

The immutable sources the wiki synthesizes from and cites — never edited to match the wiki. These live alongside the wiki in this vault (`helpdesk-vault/`), except `FUTURE.md` and `README.md` which sit at the repository root:

- `plans/` — per-slice architect plans plus sibling `*-reviews/` reviewer reports (append-only delivery history).
- `contracts/streaming-v1.md` — the pinned A↔B streaming handshake, authoritative over the wiki's summary of it.
- `knowledge/` — the seed KB corpus (`faq.md`, `shipping.md`, `returns.md`).
- `PROGRESS_REPORT.md` — the stakeholder-facing status narrative (also exported as `.pdf` / `.txt`).
- `FUTURE.md` (repo root) — the living roadmap (Shipped / Round 5 queued / backlog / decision log).
- `README.md` (repo root) — the repository's top-level quickstart.
