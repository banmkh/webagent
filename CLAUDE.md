# WebAgent — Project Brief

## 1. Project
**WebAgent** (display name since 2026-10-16; code ids stay `copilot`): an embeddable, plug-and-play
**multi-agent AI co-pilot framework** delivered as a tiny chat widget.
Once embedded in a host website it discovers the site's docs/layout/features and assists end-users —
answering questions and executing on-screen actions (API-first, with a UI-automation fallback), gated
by a 3-tier sensitivity model.

**Current status:** see `helpdesk-vault/wiki/ops/project-status.md` (branch stack, AWS state, ordered next
tasks). On `v3`: agent core, host actions, tool chaining, L3 challenge codes, the DOM-agent UI-step path
(PR #30) and Vietnamese partner-KB RAG + procedure drafter (PR #31). In progress (local branch stack): the
experiment trace log, the AWS deploy kit and the **open-web Chrome extension** (personal tokens, origin
policy, accounts + quota done; the extension itself is PR2). **Sprint mode since 2026-11-20:** every slice
ships complete — tests, wiki, Docker CI gate — never demo-only.

## 2. Tech Stack
- **Agent backend:** Python 3.12, FastAPI + LangGraph (`StateGraph`), `openai` SDK against OpenRouter.
- **Widget:** TypeScript + Vite + Preact (embeddable floating chat widget, Shadow DOM, SSE).
- **Extension:** Chrome MV3 (`extension/`, side panel + service worker + on-demand content script) reusing the widget DOM modules.
- **Runtime:** Docker (multi-stage; builder stage runs `pytest` — docker-first CI). Single uvicorn worker
  until the persistent plan store lands.
- **Source control:** Git, default `main`, integration branch `v3`; work flows through `feature/*` → PR → `v3`.

## 3. Architecture (agent core)
`classify → build_plan → guard → {execute | respond}`; plan builds but never dispatches. A separate
`run_confirm` entry re-derives the HTTP call from the stored `(action_name, args)`, single-use-claims the
plan, and (for L3) enforces a second factor.

**3-tier sensitivity** — the level is a **server-authoritative** field on each registered `Action`; the LLM
can never set or downgrade it:
- **L1 autonomous** — executes immediately (info Q&A, navigation, search).
- **L2 sensitive** — pauses for explicit confirmation (profile/data edits).
- **L3 critical** — consequence breakdown + locked two-step verification (checkout, payment, deletion).
  On the **page (UI) path** an L3 step is confirmed by typing the **fixed code `000000`** in every
  environment (owner decision 2026-11-29, `guardrails.UI_L3_CODE`) — a typed confirmation, not a second
  factor. The host-delivered one-time code stays the only real second factor (API path).

## 4. Host Communication & MCP
How the co-pilot reaches the host website — decided, and what is explicitly out of scope.

- **API-first (built):** the `ExecutionAdapter` seam. `ApiExecutionAdapter` issues plain `httpx` HTTP
  calls to the host's own API at `HOST_API_BASE_URL` (`src/copilot/actions.py`). Primary path for any
  host action that maps to a native API.
- **DOM-agent UI steps (built, opt-in, 2026-10-29):** for actions with no API the widget sends a page
  `dom_snapshot`; the **server plans** one `ui_click`/`ui_fill`/`ui_select` (level L1/L2/L3/refuse from element
  structure; L3 = payment / password change / account deletion, confirmed with the fixed code `000000`;
  secret fields and forbidden guide entries still refuse) and the **widget executes** it in the user's session (`adapter="ui"`, zero server
  HTTP). Needs `COPILOT_UI_AGENT_ENABLED` + `data-ui-agent`. Optional tighten-only Host UI Guide. See
  `helpdesk-vault/wiki/concepts/dom-agent.md`, `helpdesk-vault/wiki/concepts/dom-agent/host-ui-guide.md`.
- **Open-web extension (in progress, local stack, 2026-11-20):** a Chrome MV3 extension brings the DOM agent to
  sites that did not embed WebAgent. Personal `wa_pt_` tokens (accounts/guests, quota) decide identity; an origin
  policy + sensitive-site denylist decides where it may act; the service worker holds the token and runs the loop,
  an on-demand content script reuses the widget DOM modules. Off by default (`COPILOT_EXTENSION_ENABLED`). See
  `helpdesk-vault/wiki/concepts/open-web-extension.md` and `.../open-web-extension/extension-runtime.md`.
- **Server-side UI automation adapter (deferred stub):** a future `ui_automation` adapter driving a
  headless browser (Playwright-style). Today `_UiAutomationStub` raises `NotImplementedError`.
- **Per-request catalog (host_delegated, 2026-08-30):** the host may send `tools` with each planner
  call — exactly the tools this user may use; the planner plans only against them and snapshots the
  chosen spec on the plan (`helpdesk-vault/wiki/concepts/host-actions/per-request-catalog.md`). The
  static manifest is the fallback when no catalog is sent.
- **NOT MCP.** The co-pilot does **not** use MCP (Model Context Protocol) to talk to the host website.
  Its "tools" are the internal, server-authoritative `Action` registry (Python + HTTP), never MCP tools.
- **MCP is dev-time only.** Any MCP servers (e.g. `context7`) are used by the Claude Code build tooling,
  never inside the deployed service runtime.
- **Future option (not in scope):** a host could expose its capabilities as an MCP *server* and the
  co-pilot could act as an MCP *client* discovering/calling those tools — a possible future adapter
  alongside `api`/`ui_automation`. Do not assume MCP is in scope for current slices.

## 5. Non-Negotiable Rules
- **Security invariants** (see `helpdesk-vault/plans/slice-1-reviews/security_review.md`): level non-downgrade;
  IDOR/scope-widening arg rejection (identifiers only from `ActionBuildCtx`, never LLM args); fresh-context
  re-derive on confirm; single-use plan claim; L3 second-factor lock. Do not weaken these.
  Owner-approved exception (2026-11-29): an L3 **page** step (adapter `ui`) is unlocked by the fixed code
  `000000` in every environment instead of being refused; it keeps verify-before-claim, the attempt cap,
  single-use claim and the confirm-time level re-derive.
- **Never trust caller-supplied identity without the auth gate.** `session_ref`/`user_ref` are only trusted
  behind the `COPILOT_SERVICE_TOKEN` gate or an upstream auth proxy — or come from a personal `wa_pt_` token
  resolved by `principal.py` (extension; the token, never the body, decides session and user).
- Deferred surfaces stay clean stubs/TODOs — no half-implementations: crawl+RAG knowledge base,
  server-side UI automation adapter, DB persistence. (Real L3 2FA shipped 2026-08-26:
  host-delivered challenge codes — `helpdesk-vault/wiki/security/guardrails/verification.md`.)
- Tests are the gate — keep `pytest` green; add tests with behavior. Docker builder-stage `pytest` is CI.
- No `--no-verify`, no force-push to `main`, no destructive ops without explicit authorization.
- Commit messages: imperative, scoped, why-not-what body. **No `Co-Authored-By: Claude` trailer.**

## 6. Layout
- `src/copilot/` — the agent package (`app`, `graph`, `config`, `state`, `result`, `llm`, `sensitivity`,
  `actions`, `guardrails`, `store`, `nodes/*`).
- `tests/` — pytest suite (LLM mocked, adapter patched, in-memory plan store).
- `widget/` — TS/Vite embeddable widget (Preact).
- `extension/` — Chrome MV3 extension (open web); reuses `widget/src/dom-{snapshot,actions}.ts`. `npm test`, `npm run build`
  (`dist/`), `npm run build:bench` (`dist-bench/`, e2e only); e2e smoke `scripts/ext_e2e.py` (needs Chrome for Testing).
- `deploy/aws/` — single-host EC2 stack (compose, Caddyfile, bootstrap/deploy/push_image scripts).
- `bench/` — benchmark inputs (`origins.json`; the per-component suite lives on `feature/benchmarks`).
- `scripts/` — dev/bench helpers (`trace_view.py`, `ui_bench.py`, manifest builders).
- `helpdesk-vault/` — the project wiki (Karpathy llm-wiki: `plans/` raw sources incl. the old FUTURE/PARALLEL_BUILD
  docs, `wiki/` synthesis, `index.md`, `log.md`, `overview.md`). Partner-facing docs live in the wiki too
  (e.g. `wiki/concepts/dom-agent/host-ui-guide.md`); there is no `docs/` folder.
- `.claude/` — agents, skills, hooks, and the adapted `/orchestrate` pipeline (ported from mavera).

## 7. Pipeline
`/orchestrate [feature|bugfix|refactor] "<description>"` runs the multi-agent pipeline
(EXPLORE → DISCUSS → PLAN → IMPLEMENT → REVIEW → SECURITY → QA → EVALUATE → DOCUMENT → COMMIT) with
scope + plan approval gates. Worktrees branch off `origin/main`. See `.claude/commands/orchestrate.md`.

## 8. Config (env)
`OPENROUTER_API_KEY`, `COPILOT_MODEL`, `HOST_API_BASE_URL`, `COPILOT_SERVICE_TOKEN` (auth gate; empty = dev,
unauthenticated), `COPILOT_DEV_MODE` (`true` dev default; `false` fail-fast on weak L3 verify code),
`DEV_VERIFY_CODE` (dev-mode fallback only), `COPILOT_VERIFY_PEPPER`, `COPILOT_VERIFY_MAX_ATTEMPTS`,
`PLAN_TTL_SECONDS`, `COPILOT_TRACE` / `COPILOT_TRACE_LOG` (experiment trace, off by default), `COPILOT_EXTENSION_ENABLED` + `COPILOT_EXTENSION_*` / `COPILOT_EXT_*` (open-web extension: tokens, accounts, quota; off by default). See `.env.example`.

## 9. Second Brain — the wiki (project backbone)

`helpdesk-vault/` (an Obsidian vault) hosts an **LLM-maintained wiki** (Karpathy llm-wiki pattern).
It defines the whole project: every technique, algorithm, module, and public function is documented
there.

- **Start every task at `helpdesk-vault/index.md`** (the catalog), then follow `[[wiki-links]]`
  into `helpdesk-vault/wiki/<section>/<page>.md`. `helpdesk-vault/overview.md` is the end-to-end
  synthesis.
- **Every project update updates the wiki — same session, same PR.** New code, changed behavior,
  merged slice, config change ⇒ update the touched wiki pages, refresh `helpdesk-vault/index.md`,
  append one line to `helpdesk-vault/log.md`. A change without its wiki sync is incomplete; for
  worktree A/B merges, wiki sync is part of the merge gate.
- Layers: code + `helpdesk-vault/plans/` + `helpdesk-vault/contracts/` are the immutable source
  layer; `helpdesk-vault/wiki/` is the synthesis layer the LLM owns; this CLAUDE.md section +
  `helpdesk-vault/wiki/rules/wiki-maintenance.md` are the schema. Prefer editing an existing page
  over creating a near-duplicate; when new evidence contradicts a page, flag the conflict inline —
  never silently flatten it.
- Page format: YAML frontmatter (`type/tags/updated/status/sources`), TL;DR first, `[[wiki-links]]`
  between pages, `file.py:line` references into code. Full conventions:
  `helpdesk-vault/wiki/rules/wiki-maintenance.md`.
- `helpdesk-vault/knowledge/` doubles as the **runtime seed KB corpus** (`KNOWLEDGE_DIR` default,
  `COPY`'d into the Docker image) — moving/renaming the vault requires syncing `Dockerfile`,
  `config.py`, and `.env.example`.
