# WebAgent Wiki — Catalog

LLM-maintained synthesis wiki (Karpathy llm-wiki pattern). **Every project change updates the
wiki in the same session/PR** ([[wiki/rules/wiki-maintenance]]). Pages are token-budgeted hubs
(≤ ~200 tokens); detail lives one link down — pay only for the branch you follow.

Start: [[overview]] — end-to-end synthesis · [[wiki/ops/project-status]] — **current state, branch stack, next tasks** · [[log]] — append-only change record

## Architecture
- [[wiki/architecture/agent-graph|Agent Graph]] — nine-node LangGraph; action/question/outlier lanes
- [[wiki/architecture/state-and-results|State & Results]] — CopilotState + the seven-status wire contract
- [[wiki/architecture/http-api|HTTP API]] — FastAPI surface, auth dependencies, streaming, lifespan

## Security
- [[wiki/security/sensitivity-model|Sensitivity Model]] — server-owned L1/L2/L3; LLM can never set it; L3 = host-delivered code on the API path, fixed code `000000` on the page path (not a second factor)
- [[wiki/security/guardrails|Guardrails]] — the "never do X" invariant set
- [[wiki/security/ssrf-defense|SSRF Defense]] — fail-closed crawler network guard

## Knowledge
- [[wiki/knowledge/rag-pipeline|RAG Pipeline]] — chunk → bge-small embed → cosine top-K → abstain floor
- [[wiki/knowledge/rag-pipeline/vietnamese-retrieval|Vietnamese retrieval]] — page-aware chunks, role prefixes, e5-small, diacritic-aware BM25 routing (2026-11-18)
- [[wiki/knowledge/crawler|Crawler]] — discover → fetch → 3 drop-only gates → upsert; direct ingest
- [[wiki/knowledge/database|Database]] — one pgvector Postgres; DATABASE_URL flips memory↔Pg

## LLM
- [[wiki/llm/provider-and-models|Provider & Models]] — one seam, per-role routing, bounded retry
- [[wiki/llm/failure-modes|Failure Modes]] — the live free-tier failure catalog + defenses

## Concepts
- [[wiki/concepts/actions-and-adapters|Actions & Adapters]] — registry, validation, narration, not-MCP
- [[wiki/concepts/host-actions|Host Actions]] — host-declared manifest, IDOR guard, title-resolve, tokens
- [[wiki/concepts/host-actions/per-request-catalog|Per-request Tool Catalog]] — host sends `tools` per call; planner plans only against them, snapshots the spec on the plan
- [[wiki/concepts/abstain-and-critic|Abstain & Critic]] — two abstain layers + manager-bounded critic
- [[wiki/concepts/site-profile|Site Profile]] — per-site framing + optional tighten-only `ui_guide`; draft → review → activate
- [[wiki/concepts/procedure-drafter|Procedure Drafter]] — partner document → reviewable procedures (KB page + UI-guide playbooks); ungrounded + risky step flags
- [[wiki/concepts/conversation-memory|Conversation Memory]] — client-sends-history follow-up resolution
- [[wiki/concepts/tool-chaining|Tool Chaining]] — host loop feeds `tool_results` back; `chain`/`done`, verbatim `$result:` refs
- [[wiki/concepts/answer-planner|Answer Planner]] — extension questions: classify also plans (referents, standalone query, page/kb/ui_read steps); validated; evidence-id citations; 2 LLM calls; B8 eval 2026-11-21: 100% vs 0% page-blind, ties page-dump on short pages
- [[wiki/concepts/capabilities-intent|Capabilities Intent]] — "what can you do?" answered deterministically from the request's catalog, pre-LLM short-circuit
- [[wiki/concepts/dom-agent|DOM Agent]] — server plans one `ui_click/fill/select` per snapshot, widget executes; structural L1/L2/L3/refuse levels (L3 page steps confirm with the fixed code 000000, 2026-11-29), tighten-only guide, residual risks, measurements pending
- [[wiki/concepts/open-web-extension|Open-web Extension]] — personal `wa_pt_` tokens, origin policy + sensitive-site denylist, challenge refusal, extension S3; off by default, embedded path pinned
- [[wiki/concepts/open-web-extension/extension-runtime|Extension Runtime]] — MV3 worker/content script/panel, persisted loop, settle, handoffs, ShopTest loop fixes, generalization fixes (cycle stop → page answer), topic filters behind select widgets + data-table sections, sliders + apply-before-sort, first-step retry + multi-choice selects, per-build versions, bench build, CDP e2e smoke
- [[wiki/concepts/open-web-extension/page-model|Page Model v2]] — the extension sends page text/facts/selection (PII-masked, fenced, never a level input) so the agent can read the page
- [[wiki/concepts/open-web-extension/accounts-and-quota|Extension Accounts & Quota]] — scrypt accounts, guest tokens, daily quota + shared guest spend cap, account history
- [[wiki/concepts/dom-agent/host-ui-guide|Host UI Guide (partner how-to)]] — the JSON a partner publishes; tighten-only (moved from docs/)
- [[wiki/concepts/dom-agent/level-rules|DOM Agent Level Rules]] — R1–R7 refusals and L3 rows, S1–S4 level rows (S1-get: ext GET submit L1), `ui_*` refusal codes, fixed L3 code `000000`

## Widget
- [[wiki/widget/embedding|Embedding]] — script-tag mount, Shadow DOM, host context
- [[wiki/widget/streaming-client|Streaming Client]] — SSE client, reducer, pinned v1 contract
- [[wiki/widget/rendering-and-theming|Rendering & Theming]] — per-status UI, markdown-to-JSX XSS defense

## Ops
- [[wiki/ops/docker-and-ci|Docker & CI]] — built image = passed test gate
- [[wiki/ops/latency-baseline|Latency Baseline]] — 100-flow load test 2026-08-26/27: simple actions ~29 s, prose paths 90–160 s, timeout findings
- [[wiki/ops/configuration|Configuration]] — every env key, grouped by domain
- [[wiki/ops/testing|Testing]] — offline-first suite layout
- [[wiki/ops/project-status|Project Status]] — where the project is, the local branch stack, AWS state, ordered next tasks
- [[wiki/ops/deploy-aws|Deploy on AWS]] — one EC2, Docker Compose, Caddy auto-HTTPS, `KB_BACKEND=memory` (not running since 2026-12-08)
- [[wiki/ops/hosting-wsl-tunnel|Hosting on WSL + tunnel]] — since 2026-12-08: LAN WSL host, Cloudflare quick tunnel (address changes), ShopTest widget demo, laptop fallback
- [[wiki/ops/webvoyager-benchmark|WebVoyager sample]] — public benchmark: 48 frozen tasks on 12 live sites, pre-committed protocol, two judges
- [[wiki/ops/admin-users-page]] — `/admin/users`: admin sign-in, accounts, quota, usage, lock, reset
- [[wiki/ops/user-feedback|User Feedback]] — per-answer 👍/👎 in the extension → `ext_feedback`; admin list + trace by turn id (`ext-<loop>*`); 👎 feedback cases (what the agent saw + page at vote, consent on by default) → `ext_feedback_case`, `scripts/replay_case.py`
- [[wiki/ops/trace-log|Trace Log]] — experiment trace: every request, node, LLM call and client event as JSONL (`COPILOT_TRACE`)

## History & Rules
- [[wiki/history/slices|Slices]] — delivery arc, decision log, worktree model
- [[wiki/rules/wiki-maintenance|Wiki Maintenance]] — project law incl. the ≤200-token page budget

## Raw layer (not wiki, exempt from the budget)
- `plans/` — per-slice architect plans + reviewer reports (append-only)
- `contracts/streaming-v1.md` — pinned A↔B handshake (+ additive DOM-agent `dom_snapshot` / `plan.ui`), authoritative over any wiki summary
- `helpdesk-vault/wiki/concepts/dom-agent/host-ui-guide.md` (repo root) — partner how-to for the Host UI Guide
- `knowledge/` — seed KB corpus (doubles as the runtime KNOWLEDGE_DIR)
- `PROGRESS_REPORT.md` — stakeholder status narrative
- `helpdesk-vault/plans/roadmap-future.md` / `README.md` (repo root) — roadmap / quickstart
- `helpdesk-vault/plans/webagent-generalization-plan.md` — DRAFT (2026-11-24): root causes from a 20-task multi-site suite + ranked general improvements
- [[plans/site-docs-plan|Site docs plan]] (draft) — read each website's own help pages in the background, per-site store, cited answers, then guided procedures; freshness, poisoning rules, go/no-go measurement
- `helpdesk-vault/plans/learned-workflows-plan.md` — DRAFT (2026-11-23, awaiting approval): per-account learned workflows for the extension (save a successful run, hint it next time)
