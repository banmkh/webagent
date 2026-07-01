# Co-Pilot Framework — Project Brief

## 1. Project
An embeddable, plug-and-play **multi-agent AI co-pilot framework** delivered as a tiny chat widget.
Once embedded in a host website it discovers the site's docs/layout/features and assists end-users —
answering questions and executing on-screen actions (API-first, with a UI-automation fallback), gated
by a 3-tier sensitivity model.

**Current status:** slice 1 shipped — the Python FastAPI + LangGraph agent core (classification,
orchestration graph, 3-tier sensitivity guardrail engine, API-first action registry). Widget is a stub.

## 2. Tech Stack
- **Agent backend:** Python 3.12, FastAPI + LangGraph (`StateGraph`), `openai` SDK against OpenRouter.
- **Widget:** TypeScript + Vite + React (embeddable floating chat widget). Currently a stub.
- **Runtime:** Docker (multi-stage; builder stage runs `pytest` — docker-first CI). Single uvicorn worker
  until the persistent plan store lands.
- **Source control:** Git, default + integration branch `main`; work flows through `feature/*` → PR → `main`.

## 3. Architecture (agent core)
`classify → build_plan → guard → {execute | respond}`; plan builds but never dispatches. A separate
`run_confirm` entry re-derives the HTTP call from the stored `(action_name, args)`, single-use-claims the
plan, and (for L3) enforces a second factor.

**3-tier sensitivity** — the level is a **server-authoritative** field on each registered `Action`; the LLM
can never set or downgrade it:
- **L1 autonomous** — executes immediately (info Q&A, navigation, search).
- **L2 sensitive** — pauses for explicit confirmation (profile/data edits).
- **L3 critical** — consequence breakdown + locked two-step verification (checkout, payment, deletion).

## 4. Non-Negotiable Rules
- **Security invariants** (see `docs/plans/slice-1-reviews/security_review.md`): level non-downgrade;
  IDOR/scope-widening arg rejection (identifiers only from `ActionBuildCtx`, never LLM args); fresh-context
  re-derive on confirm; single-use plan claim; L3 second-factor lock. Do not weaken these.
- **Never trust caller-supplied identity without the auth gate.** `session_ref`/`user_ref` are only trusted
  behind the `COPILOT_SERVICE_TOKEN` gate or an upstream auth proxy.
- Deferred surfaces stay clean stubs/TODOs — no half-implementations: crawl+RAG knowledge base, DOM
  grounding, UI-automation fallback adapter, real 2FA, DB persistence.
- Tests are the gate — keep `pytest` green; add tests with behavior. Docker builder-stage `pytest` is CI.
- No `--no-verify`, no force-push to `main`, no destructive ops without explicit authorization.
- Commit messages: imperative, scoped, why-not-what body. **No `Co-Authored-By: Claude` trailer.**

## 5. Layout
- `src/copilot/` — the agent package (`app`, `graph`, `config`, `state`, `result`, `llm`, `sensitivity`,
  `actions`, `guardrails`, `store`, `nodes/*`).
- `tests/` — pytest suite (LLM mocked, adapter patched, in-memory plan store).
- `widget/` — TS/Vite embeddable widget (stub).
- `docs/plans/` — architect plans + `<slug>-reviews/` reviewer reports.
- `.claude/` — agents, skills, hooks, and the adapted `/orchestrate` pipeline (ported from mavera).

## 6. Pipeline
`/orchestrate [feature|bugfix|refactor] "<description>"` runs the multi-agent pipeline
(EXPLORE → DISCUSS → PLAN → IMPLEMENT → REVIEW → SECURITY → QA → EVALUATE → DOCUMENT → COMMIT) with
scope + plan approval gates. Worktrees branch off `origin/main`. See `.claude/commands/orchestrate.md`.

## 7. Config (env)
`OPENROUTER_API_KEY`, `COPILOT_MODEL`, `HOST_API_BASE_URL`, `COPILOT_SERVICE_TOKEN` (auth gate; empty = dev,
unauthenticated), `COPILOT_DEV_MODE` (`true` dev default; `false` fail-fast on weak L3 verify code),
`DEV_VERIFY_CODE`, `PLAN_TTL_SECONDS`. See `.env.example`.
