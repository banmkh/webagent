# WebAgent — the embeddable AI co-pilot for any website

*WebAgent: Xây dựng framework nhúng trợ lý ảo AI hỗ trợ người dùng trên website.*
(Display name only — the `copilot` package, `COPILOT_*` env vars and `window.Copilot` keep their names.)

**WebAgent** is an embeddable, multi-agent AI co-pilot for host websites. A FastAPI + LangGraph service that
answers questions from a site's docs (grounded RAG with abstention) and performs **host-declared
actions** on the user's behalf. It reaches users two ways:

- **Embedded widget:** a single `<script>` tag the site owner adds.
- **Chrome extension (MV3):** a side panel that works on sites that never embedded WebAgent. The
  user grants each site. The extension can read the page text (Page Model v2) and answer from it.

Current release: **v0.1.0** (2026-12-18). Notes and packages: [Release v0.1.0](#release-v010).

- `POST /v1/chat` · `POST /v1/chat/stream` — classify → answer or plan an action, routed by
  server-authoritative sensitivity.
- `POST /v1/confirm/{plan_id}` — execute a previously proposed L2/L3 action after confirmation
  (L3: with the one-time code the host delivered to the user).
- `POST /v1/revise/{plan_id}` — the user edited a confirm card's parameters; a brand-new plan goes
  through full validation, the old one is consumed.
- `POST /v1/admin/*` — crawl/ingest docs, observability, and the site-profile drafter.
- `/v1/ext/*` — extension sign-in, guest tokens, daily quota, history and 👍/👎 feedback
  (only with `COPILOT_EXTENSION_ENABLED`).
- `/v1/admin/panel` — user management page with its own admin sign-in.
- `GET /healthz` — liveness probe.

Two execution modes (`COPILOT_EXECUTION_MODE`): **`dispatch`** — the co-pilot calls the host's API
itself; **`host_delegated`** (the steam-clone deployment) — the co-pilot is a *plan-only* planner behind
the host backend, which executes tools in-process under the user's own session and can chain several
tools per message.

> All diagrams below are Mermaid — GitHub renders them inline.

---

## 1. System architecture

A widget embedded in the host page talks to the co-pilot service, which calls an LLM backend, the
host's own API (for actions), and Postgres/pgvector (plans, corpus, profiles).

```mermaid
flowchart LR
    subgraph Browser["Host website (browser)"]
        Page["Host page"]
        Widget["Co-pilot widget<br/>(shadow-DOM script)"]
        Ext["Chrome extension<br/>(side panel, any granted site)"]
        Page --> Widget
        Page -.-> Ext
    end

    subgraph Edge["Host backend"]
        HostAPI["Host API<br/>actions + token mint"]
    end

    subgraph Copilot["Co-pilot service :8095"]
        API["FastAPI<br/>/v1/chat · /v1/confirm · /v1/admin"]
        Graph["LangGraph agent<br/>10 nodes"]
        API --> Graph
    end

    subgraph Data["State + knowledge"]
        PG[("Postgres + pgvector<br/>plans · corpus · site_profile")]
        KB["Knowledge index<br/>bge-small / multilingual-e5 + BM25"]
    end

    LLM["LLM backend<br/>OpenRouter / local shim / self-hosted Qwen"]

    Widget -- "chat + history + tokens" --> API
    Ext -- "chat + Page Model v2 + personal token" --> API
    Graph -- "classify / answer / draft" --> LLM
    Graph -- "dispatch mode: execute action (forward user token)" --> HostAPI
    Graph --> KB
    Graph --> PG
    Widget -. "mint copilot JWT + api_token" .-> HostAPI
```

In **host_delegated** mode the arrows change: the widget talks to the *host backend*, which proxies to
the co-pilot with the user's verified identity and roles **and a per-request `tools` catalog — exactly
the tools this user may use** (the host's list *is* the permission; the planner never second-guesses
it). The host receives `{"status":"execute","tool_name","args","plan_id"}` descriptors, runs the tool
in-process, and feeds structured `tool_results` back for the next step.

```mermaid
sequenceDiagram
    participant W as Widget
    participant H as Host backend (:8000)
    participant CP as Co-pilot planner (:8095)
    W->>H: "write an intro for darkforest, then create it at $12"
    H->>CP: /v1/chat {message, host_context{user_ref, roles}, tools[...role-filtered catalog]}
    CP-->>H: execute generate_game_content, chain:true
    H->>H: run tool in-process (audit row)
    H->>CP: /v1/chat + tool_results[{output}]
    CP-->>H: needs_confirmation create_game (description = "$result:0.description", verbatim), chain:false
    H-->>W: confirm card (editable)
    W->>H: confirm (or revise, then confirm)
    H->>CP: /v1/confirm/{plan_id}
    CP-->>H: execute create_game
    H->>H: run tool → executed
```

---

## 2. A chat turn — the agent graph

Every turn compiles to one `StateGraph`. `classify` routes into **action**, **question**, or a
terminal **outlier/greeting/capabilities**. Questions run a retrieval-grounded answer with a bounded
critic loop. When the extension sent the page text, a question goes to `plan_answer` instead: it
answers from the page, the KB, or one linked page, and may ask for a step toward the answer.
Actions are planned, guarded by sensitivity, then executed (or held for confirmation); actions are planned, guarded by sensitivity, then executed (or held for confirmation).
"What can you do / what tools can I use?" is answered **deterministically** from the request's own
tool catalog, grouped by sensitivity tier — common phrasings short-circuit before any LLM call, and
the list is never LLM-written (`src/copilot/capabilities.py`).

```mermaid
flowchart TD
    START(["user message"]) --> classify

    classify -->|action| build_plan
    classify -->|question| retrieve
    classify -->|question + page text| plan_answer
    classify -->|outlier / greeting / capabilities| respond

    plan_answer -->|evidence found| generate
    plan_answer -->|open a linked page| build_plan
    plan_answer -->|no evidence| respond

    build_plan --> guard
    guard -->|L1 autonomous| execute
    guard -->|L2/L3 needs confirm| respond
    execute --> respond

    retrieve -->|hits| generate
    retrieve -->|empty / low score| respond

    generate -->|answer| evaluate
    generate -->|abstain| respond
    evaluate --> manager
    manager -->|score low, attempts left| generate
    manager -->|ok / budget spent| respond

    respond(["AgentResult"]) --> DONE([END])
```

Not drawn: on a multi-step page task, `plan_answer`, `generate` and `build_plan` can go back to
`classify` for the next step (`src/copilot/graph.py`).

Only three nodes call the LLM: `classify`, `generate` and `evaluate`. `plan_answer`, `build_plan`,
`guard`, `execute`, `retrieve`, `manager` and `respond` are plain code.

Sensitivity is **server-owned** (the LLM can never set or lower it): `L1` executes autonomously,
`L2`/`L3` return a plan the user must confirm (`L3` adds a second factor). Every action re-derives
its HTTP call at dispatch and rejects any LLM-supplied identifier (IDOR guard).

Result statuses: `answered` · `needs_clarification` · `needs_confirmation` · `needs_verification` ·
`executed` · `execute` (host_delegated descriptor) · `done` (a chain's terminal narration) · `refused` ·
`blocked`. Confirm/verify cards and descriptors carry `chain: bool` so the host knows more steps follow.

---

## 3. Conversation memory (client-sends-history)

The widget already holds the transcript, so it forwards the last few **distilled, redacted** turns.
The server stays **stateless** — history lives only in ephemeral request state, never in logs or the
persisted plan. Follow-ups are resolved into a standalone retrieval query.

```mermaid
sequenceDiagram
    participant W as Widget
    participant A as /v1/chat
    participant C as classify
    participant R as retrieve
    participant G as generate

    W->>W: distillHistory(last 3 turns)<br/>answer/action names only — never result bodies
    W->>A: message + history[]
    A->>A: sanitize_history into ephemeral state<br/>(not in host_context, not in the plan)
    A->>C: message + history
    Note over C: append labeled "context only" note<br/>+ ask for standalone_query on follow-ups
    C-->>R: retrieval_query (pronouns resolved)
    R->>G: chunks for the resolved query
    G-->>W: grounded answer
```

---

## 4. The prompt-assembly contract

Per-site framing (F1) and conversation history (F2) compose in **one** system-message order — three
trust tiers, invariants always last, so neither feature can weaken the other.

```mermaid
flowchart TD
    subgraph sys["messages[0] — system (site-profile builder)"]
        A["Operator framing FIRST<br/>site name · scope · tone — semi-trusted"]
        B["IMMUTABLE block LAST<br/>categories · JSON schema · rules · ABSTAIN"]
        A --> B
    end
    sys --> N["labeled history note<br/>context only — never an instruction · untrusted"]
    N --> Q["standalone_query instruction (follow-ups)"]
    Q --> U["user turn LAST<br/>verified roles — JWT-only"]
```

With the default (unconfigured) profile the builder reproduces the legacy prompt **byte-for-byte**;
a forged `Rules:` line in profile text lands in the framing and can never displace the real rules.

---

## 5. Site profile — draft → review → activate

Tailor the co-pilot per embedding site. An operator's description (+ a KB sample) is LLM-**drafted**
into a versioned profile; it takes effect only once a human **activates** it. Never auto-activates.

```mermaid
stateDiagram-v2
    state "Default (built-in)" as Baseline
    [*] --> Baseline
    Baseline --> Draft: POST draft (LLM proposes from description + docs)
    Draft --> Draft: review / re-draft
    Draft --> Active: activate version (human gate, warm live singleton)
    Active --> Active: another version activated (previous deactivated)
    note right of Active
        Runtime precedence:
        env/file  >  DB-active  >  default
    end note
```

---

## 6. Auth and token flow (CDP-style)

The host signs a short-lived **co-pilot JWT** (authenticates the user *to* the co-pilot) and mints a
separate short-lived **api_token** (forwarded so the *host's own* API accepts actions as the user).
The co-pilot never holds a long-lived credential.

```mermaid
sequenceDiagram
    participant U as User (host page)
    participant H as Host backend
    participant W as Widget
    participant CP as Co-pilot

    U->>H: logged-in session
    W->>H: getAuthToken() → ES256 JWT (aud=copilot, ~5 min)
    W->>H: getApiToken() → HS256 api_token (scope=copilot, 5 min)
    W->>CP: chat + auth_token + api_token
    CP->>CP: verify JWT (public key) → roles from claims
    Note over CP: guest → docs Q&A only<br/>authenticated → actions unlocked
    CP->>H: execute action, Authorization Bearer api_token
    H-->>CP: result (as the real user)
```

Roles come **only** from the verified JWT (never from history or client fields) and are enforced
server-side at `plan`/`guard`, regardless of what the classifier suggested.

---

## 7. Widget chat persistence (per-user, logout-aware)

The transcript is kept in per-user Web Storage so a reload keeps the conversation. Logout clears the
on-screen view but retains the stored transcript; login restores it — history never crosses accounts.

```mermaid
stateDiagram-v2
    [*] --> Guest
    Guest --> Active: window.Copilot.restore(user) — login loads that user's transcript
    Active --> Active: chat → persist per-user key
    Active --> Guest: window.Copilot.reset() — logout clears VIEW, keeps storage
    Guest --> Active: restore(user) — history returns
    note right of Active
        sessionStorage: survives reload,
        clears on browser close
        (one-line swap to localStorage)
    end note
```

---

## 8. Tool chaining and resume-after-confirm (host_delegated)

One message can drive several tools. The host executes an `execute` descriptor and calls `/v1/chat`
again with the same message plus `tool_results` — the *structured* output of what already ran. The
planner sees them as a labeled context-only note and either picks the next action or declares `done`.
Arg values may reference an earlier output verbatim (`"$result:0.description"`), resolved server-side
before validation, so generated text is never re-typed by the model. A chain that pauses on an L2/L3
card resumes after the user confirms (the host keeps the chain context; the planner stays stateless).

**Per-request tool catalog** — each planner call may carry `tools`: the exact actions *this* user may
use, already role-filtered by the host (steam-clone: 22 gamer / 18 dev tools). The classify prompt
lists exactly those tools, anything else is `unknown_action`, and the chosen spec (sensitivity, args,
enums, consequences) is **snapshotted onto the plan**, so confirm/revise work without resending the
catalog — and a fresh catalog that no longer contains the action refuses with `role_not_permitted`.
Absent `tools`, the static manifest + the planner's own role gate apply unchanged.

## 9. Editable confirm cards

Every confirm/verify card lists the exact parameters (from the action's declared allow-list,
including closed sets like `length: short|medium|long`) and offers **Edit**. An edit never mutates the
pending plan: the edited values go through the identical validation as LLM values, the old plan is
atomically consumed, and a fresh card is issued (`plan.revised_from`).

## 10. Real L3 second factor

When a plan reaches L3 the planner mints a random 6-digit one-time code, stores only its HMAC, and hands
the code to the host backend in the `X-Copilot-Challenge` **response header** (never the body, so a
passthrough proxy can't leak it). The host delivers it out-of-band (steam-clone: an in-app message); the
user types it into the Verify card. Wrong codes are counted; the third burns the plan
(`verification_locked`). Dev mode still accepts `DEV_VERIFY_CODE` as a fallback.

## 11. Performance (measured)

100 real user flows through the steam-clone site (gamer + dev, 10 request types, 2 concurrent,
gemma-4-26B on llama.cpp behind a Cloudflare tunnel):

| Request | before | after (`COPILOT_LLM_THINKING=off`, streaming) |
|---|---|---|
| Simple actions (wishlist, search, create + confirm) | ~29 s | **~7 s** |
| Docs Q&A | ~99 s, frequent timeouts | **~12 s** |
| Generate a store description | ~108 s | **~22 s** |
| Multi-step chain (intro → create → confirm) | never completed | **~50 s** |

Details, per-run tables and the remaining levers: `helpdesk-vault/wiki/ops/latency-baseline.md`.
The same switches apply to hosted backends: on OpenRouter (`z-ai/glm-4.7-flash`, reasoning
disabled) a classify round-trip is **1–2 s**, and capability/greeting replies are **<50 ms** (no
LLM call at all).

## Repository map

| Path | What |
|------|------|
| `src/copilot/nodes/` | The 10 graph nodes (classify · retrieve · plan_answer · generate · evaluate · manager · plan · guard · execute · respond) |
| `src/copilot/ui_page_model.py` · `nodes/answer_plan.py` | Page Model v2 parsing (PII-masked page text) + the answer planner |
| `src/copilot/principal.py` · `accounts.py` · `ext_routes.py` · `ui_origin.py` | Extension identity, accounts and quota, `/v1/ext/*`, origin policy and sensitive-site denylist |
| `src/copilot/admin_panel.py` · `admin_users.py` | `/admin/users` page and admin accounts (`python -m copilot.admin_users set <name>`) |
| `src/copilot/feedback_cases.py` | 👍/👎 storage + replayable feedback cases |
| `src/copilot/trace.py` · `trace_http.py` | Experiment trace log (`COPILOT_TRACE`) |
| `src/copilot/knowledge/` | Chunking, embeddings, in-memory/pgvector index, Vietnamese BM25 routing |
| `src/copilot/procedure_drafter.py` | Drafts reviewable procedures from a partner's documentation |
| `extension/` | Chrome MV3 extension: service worker, content script, side panel, options |
| `bench/` · `bench-results/` | B8 page-question bench, WebVoyager sample, extension benches |
| `deploy/aws/` | One-host production stack (Compose, Caddy TLS, Postgres) |
| `src/copilot/site_profile.py` · `profile_store.py` · `profile_drafter.py` | Per-site prompt framing + the draft→activate flow |
| `src/copilot/history.py` | Conversation-memory sanitize / inject / follow-up resolution |
| `src/copilot/actions.py` · `action_manifest.py` | Host-declared actions, sensitivity, IDOR guard, closed-set (`enum`) args |
| `src/copilot/chain.py` | Tool chaining: `tool_results` sanitizing, `$result:` refs, `done` recovery |
| `src/copilot/capabilities.py` | "What can you do?" — deterministic catalog-derived reply, pre-LLM short-circuit |
| `src/copilot/ui_agent.py` · `textutil.py` | DOM agent: snapshot parsing, structural L1/L2/L3/refuse rules, frozen UI-step actions, nonce-fenced prompt note |
| `widget/src/dom-snapshot.ts` · `dom-actions.ts` · `ui-agent.ts` | Page snapshot, step executor, client loop (framework-free core) |
| `scripts/ui_bench.py` | Aggregates per-request LLM usage lines (`COPILOT_USAGE_LOG`) into a task table |
| `src/copilot/guardrails.py` | Sensitivity routing + the L3 challenge-code verifier + the fixed UI L3 code (`UI_L3_CODE`) |
| `src/copilot/llm.py` | LLM client (retries; thinking-off + streaming defaults for local backends) |
| `scripts/build_steamclone_manifest.py` · `manifests/` | Generates the host action catalog from the steam-clone tool registry |
| `src/copilot/result.py` | `AgentResult`/`StepResult` contract + failed-step error surfacing (`error_summary`) |
| `src/copilot/db.py` · `store.py` | Postgres/pgvector schema + plan/profile stores |
| `widget/src/` | The embeddable widget (shadow-DOM, streaming, persistence, history distiller) |
| `helpdesk-vault/` | LLM-maintained knowledge wiki (the merge gate + the runtime KB corpus) |

Three-tier sensitivity (server-authoritative; the LLM can never emit or downgrade it):

| Level | Value | Behavior |
|---|---|---|
| `L1_AUTONOMOUS` | 1 | Execute immediately |
| `L2_CONFIRM` | 2 | Require explicit user confirmation |
| `L3_CRITICAL` | 3 | Require confirmation + second-factor code |

---

## Quick start

```sh
cp .env.example .env          # set OPENROUTER_API_KEY (or COPILOT_LLM_BASE_URL) and HOST_API_BASE_URL
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
uvicorn copilot.app:app --reload
```

`.env` is the single source of truth for the LLM endpoint (`COPILOT_LLM_BASE_URL`, `COPILOT_MODEL`,
token caps); `/set-llm <url>` (Claude Code command) rewrites it and recreates the container when a tunnel
rotates. Key switches: `COPILOT_EXECUTION_MODE=dispatch|host_delegated`, `COPILOT_LLM_THINKING`,
`COPILOT_LLM_STREAM`, `COPILOT_VERIFY_PEPPER`, `COPILOT_VERIFY_MAX_ATTEMPTS`. See `.env.example`.

## DOM agent (opt-in): operate the page itself

For hosts with no API for an action, the widget sends a snapshot of the page's interactive elements; the
server plans **one** `ui_click` / `ui_fill` / `ui_select` at a time and decides its level from the element's
structure (L1 auto, L2 confirm card, L3 card, or refused). Since 2026-11-29 payment, password change and
delete-account steps are **L3**: the card asks the user to type the fixed code `000000` (every
environment; a typed confirmation, not a second factor). Card/password/one-time-code fields are still
refused — the user fills those. The widget performs the step in the user's own session; the loop stops at 8 steps. Off by
default: needs `COPILOT_UI_AGENT_ENABLED=true`, `COPILOT_SITE_ORIGIN`, and `data-ui-agent="true"` on the
script tag. Partners can publish an optional tighten-only guide
(`/.well-known/copilot-guide.json`) — see [`helpdesk-vault/wiki/concepts/dom-agent/host-ui-guide.md`](helpdesk-vault/wiki/concepts/dom-agent/host-ui-guide.md); design in
`helpdesk-vault/wiki/concepts/dom-agent.md`.

Demo run (hash-routed shop in `widget/demo-shop.html`):

```sh
cd widget && npm run build && python3 -m http.server 8080       # shop + dist + guide
COPILOT_UI_AGENT_ENABLED=true COPILOT_SITE_ORIGIN=http://localhost:8080 \
COPILOT_CORS_ORIGINS=http://localhost:8080 COPILOT_SERVICE_TOKEN=demo-token-123 \
CRAWL_ALLOW_PRIVATE=true COPILOT_DEV_MODE=true COPILOT_ACTIONS_MANIFEST='{"version":1,"actions":[]}' \
uvicorn copilot.app:app --port 8095                              # then open :8080/demo-shop.html
```

Known limits: in the embedded widget a full-document navigation ends the loop (the extension continues);
a misleading label on a plain JS button runs at L1.

## Chrome extension (open web)

The same DOM agent for sites that did **not** embed WebAgent: a Chrome MV3 side-panel extension that signs in
to a WebAgent server (account, invite code or guest) and works on sites the user grants.

- **Reads the page (Page Model v2):** besides the controls it sends page type, regions, the main text
  (at most 24 sections / 6000 characters), facts and the user's selection, PII-masked. Questions about
  the page are answered from it with citations (`plan_answer`). The embedded widget still sends only
  the controls (snapshot v1).
- **Multi-step tasks:** the loop survives full page loads (the content script is re-injected), and a
  request that hit the step limit can be continued.
- **Accounts and quota:** accounts (scrypt passwords, server-side history, 200 messages/day by default)
  or guests (device token, 20 messages/day, shared daily spend cap). The admin sets per-account quotas
  on `/admin/users`.
- **Feedback:** 👍/👎 under every answer; a 👎 can keep a replayable case of what the agent saw and did.

```sh
cd extension && npm install
npm test                      # unit + in-process integration (jsdom)
npm run build                 # → extension/dist  (chrome://extensions → Load unpacked)
python3 scripts/ext_e2e.py    # 10-case CDP smoke vs a stub backend (needs Chrome for Testing)
```

Server side: `COPILOT_EXTENSION_ENABLED=true` + `COPILOT_UI_AGENT_ENABLED=true`; accounts via
`COPILOT_EXT_SIGNUP=invite|open` or the admin routes. Banking, health, government, sign-in and private-network
sites are refused before anything is uploaded. Details: `helpdesk-vault/wiki/concepts/open-web-extension*`.

The build bakes in its default server (`WEBAGENT_BACKEND=https://… npm run build`); users can change it
on the Options page. Each build gets its own version (`0.1.<day>.<minute>`) so Chrome reloads the worker.

## Tests & Docker

```sh
pytest -q                     # full suite (Docker build runs this as the CI gate)
docker compose up             # copilot + Postgres/pgvector
```

The builder stage bakes the ONNX embedding models (`bge-small-en-v1.5` and
`multilingual-e5-small`) *before* copying source, so code edits reuse the cached
model layer and do not download them again. The runtime image is about 1.5 GB.

> **Known issue:** although the models are in the image, loading them still contacts
> HuggingFace. A container started with no network cannot load the embedding model,
> so KB answers fail. Do not restart the server while its network is down.

## Observability

- **Trace log:** `COPILOT_TRACE=meta|content|full` + `COPILOT_TRACE_LOG=/path/trace.jsonl` writes every
  request, agent step, LLM call and (opt-in) UI event as one JSON line sharing a `cid`. `full` includes
  prompts and page snapshots, for test phases only; credentials are masked at every level. Read with
  `scripts/trace_view.py` or `GET /v1/admin/traces`.
- **Cost:** the provider-reported cost of every LLM call is recorded.
- **Feedback:** extension 👍/👎 votes and cases, linked to the turn's trace.

## Deploy

- **AWS (reference):** `deploy/aws/` runs one EC2 host with Docker Compose, Caddy (Let's Encrypt) and
  Postgres/pgvector. See `helpdesk-vault/wiki/ops/deploy-aws.md`. Not running since 2026-12-08 (account
  locked).
- **Current:** the same image on a WSL2 host behind a Cloudflare quick tunnel. The public address
  changes whenever the tunnel restarts, and the extension build must point to the new one. See
  `helpdesk-vault/wiki/ops/hosting-wsl-tunnel.md`.

## Evaluation

| What | Result | Files |
|---|---|---|
| Vietnamese partner KB retrieval (Hit@4, 115 questions) | 49.6% → **92.2%** with `multilingual-e5-small` + BM25 routing | `helpdesk-vault/wiki/knowledge/rag-pipeline/vietnamese-retrieval.md` |
| B8 page-grounded questions | answerable: ours 100%, page-blind 0% | `bench/results/2026-11-21-b8/` |
| WebVoyager sample, round 2 (48 new tasks, 12 live sites, two LLM judges) | 9/48 → **20/48** (41.7%), McNemar p = 0.003 | `bench/webvoyager/results/2026-12-03-round2/` |

Not comparable number to number with published WebVoyager results (subset, other judges, other date).
The component benchmarks B1–B7 (guardrail, IDOR, manipulation, DOM levels, …) are on the
`feature/benchmarks` branch.

## Demo script — the developer flow (chaining, editing, approval, 2FA)

Log into the host as a **dev** (`bob_dev` / `password123`) and open the Dev Dashboard.

| # | Say this | What happens |
|---|----------|--------------|
| 1 | `Write an intro for darkforest2 — an adventure horror sequel where the child returns to the forest to rescue a friend — then create that game for me at 15 dollars.` | intro generated → **Confirm** card for `create_game` carrying the *generated* intro (~4 min through the tunnel with the content LLM). Click **Edit** to change the price, then **Confirm**. |
| 2 | (as an **admin**, e.g. `molly_admin`) `Approve the game darkforest2.` | `approve_game` Confirm card → approved (new games start `pending`; sales need approval first). |
| 3 | (as the dev) `Put darkforest2 on sale with a 20% discount ending 2026-12-31.` | **Verify** card: a one-time code arrives in your site **Messages** inbox; type it → executed. A wrong code is retryable; the third wrong code cancels the plan. In dev mode `000000` also works. |

## Demo script — every gamer action via natural language

Log into the host as a **gamer** (`alice_gamer` / `password123`) and type these into the widget
verbatim. L2 actions show a **Confirm** card; L3 actions ask for the verification code (see above).

| # | Say this | Action | Level | What you'll see |
|---|----------|--------|-------|-----------------|
| 1 | `show my profile` | `get_profile` | L1 | id / email / role / balance, executed instantly |
| 2 | `show my wishlist` | `list_wishlist` | L1 | your wishlist (`add Palworld to my wishlist` is the L2 twin) |
| 3 | `check my wallet balance` | `get_balance` | L1 | balance + recent transactions |
| 4 | `show me racing games in the store` | `list_games` | L1 | genre-filtered store search |
| 5 | `show details of Portal 2` | `get_game` | L1 | title resolved to its id server-side |
| 6 | `list my owned games` | `list_owned` | L1 | your library |
| 7 | `show me the community user directory` | `browse_directory` | L1 | public profiles |
| 8 | `show the community feed` | `list_feed` | L1 | recent posts |
| 9 | `what is this website about?` | — (docs Q&A) | — | grounded answer with citations from the site's help pages |
| 10 | `update my bio to 'Testing the co-pilot'` | `update_social_profile` | L2 | Confirm card → bio updated |
| 11 | `get a download link for Wreckfest` | `get_download_link` | L2 | Confirm card → link (404 if the seed game has no uploaded file) |
| 12 | `redeem the game key ABCD-1234-EFGH` | `redeem_key` | L2 | Confirm card → clean 404 for an invalid key (error-path demo) |
| 13 | `change my email to alice@steamclone.test` | `update_profile` | L2 | Confirm card → 422 **with the validator's reason** (`.test` is a reserved TLD — error-surfacing demo; use a real domain to succeed) |
| 14 | `topup my wallet with 25` | `topup_wallet` | L3 | Verify card → inbox code (dev: `000000`) → balance +25 |
| 15 | `buy DiRT Rally` | `purchase_game` | L3 | title resolved → Verify card → inbox code → game in library (409 if already owned) |
| 16 | `what can you do?` | — (capabilities) | — | instant tiered list of *your* available actions — rendered from the catalog, no LLM call |

Notes for a smooth demo: #13 and #12 are *deliberate* failures showing how the
widget surfaces backend reasons; #15 needs a game the account doesn't own yet;
follow-ups like "how much does it cost?" after #5 exercise conversation memory;
an off-topic request ("what's the weather in Hanoi?") is politely declined.

See `helpdesk-vault/` for the deep-dive wiki (architecture, security model, RAG pipeline, per-feature concepts).

## Release v0.1.0

First release, 2026-12-18, from branch `feature/owe-pr2`.

**Installation guide (Vietnamese, step by step for server, extension and widget):**
[`HUONG-DAN-CAI-DAT.md`](HUONG-DAN-CAI-DAT.md).

| Package | Content |
|---|---|
| `webagent-extension-v0.1.0.zip` | Chrome extension (MV3, Chrome 116+): `chrome://extensions` → Developer mode → Load unpacked |
| `webagent-widget-v0.1.0.zip` | Embeddable widget bundles |
| `webagent-source-v0.1.0.tar.gz` | Source; build the server image with `docker build .` (runs the test suite) |

Tests at release: backend 1338 passed / 14 skipped, widget 265 passed, extension 182 passed / 3 skipped.

Known limits:
- The packaged extension points to a Cloudflare quick tunnel; when that address changes, set the server on
  the Options page.
- L3 page steps use the fixed typed code `000000`, a confirmation and not a real second factor.
- Poisoned text inside the knowledge base can be repeated by RAG answers; review documents before ingesting.
- The embedding model needs network access when it loads (see Tests & Docker).
