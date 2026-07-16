# AI Co-pilot — System Overview

An **embeddable, multi-agent AI co-pilot** for host websites. A FastAPI + LangGraph service that
answers questions from a site's docs (grounded RAG with abstention) and performs **host-declared
actions** on the user's behalf, dropped into any site as a single `<script>` widget.

- `POST /v1/chat` · `POST /v1/chat/stream` — classify → answer or plan an action, routed by
  server-authoritative sensitivity.
- `POST /v1/confirm/{plan_id}` — execute a previously proposed L2/L3 action after confirmation.
- `POST /v1/admin/*` — crawl/ingest docs, observability, and the site-profile drafter.
- `GET /healthz` — liveness probe.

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
        Page --> Widget
    end

    subgraph Edge["Host backend"]
        HostAPI["Host API<br/>actions + token mint"]
    end

    subgraph Copilot["Co-pilot service :8095"]
        API["FastAPI<br/>/v1/chat · /v1/confirm · /v1/admin"]
        Graph["LangGraph agent<br/>9 nodes"]
        API --> Graph
    end

    subgraph Data["State + knowledge"]
        PG[("Postgres + pgvector<br/>plans · corpus · site_profile")]
        KB["Knowledge index<br/>bge-small embeddings"]
    end

    LLM["LLM backend<br/>OpenRouter / local shim / self-hosted Qwen"]

    Widget -- "chat + history + tokens" --> API
    Graph -- "classify / answer / draft" --> LLM
    Graph -- "execute action (forward user token)" --> HostAPI
    Graph --> KB
    Graph --> PG
    Widget -. "mint copilot JWT + api_token" .-> HostAPI
```

---

## 2. A chat turn — the agent graph

Every turn compiles to one `StateGraph`. `classify` routes into **action**, **question**, or a
terminal **outlier/greeting**. Questions run a retrieval-grounded answer with a bounded critic
loop; actions are planned, guarded by sensitivity, then executed (or held for confirmation).

```mermaid
flowchart TD
    START(["user message"]) --> classify

    classify -->|action| build_plan
    classify -->|question| retrieve
    classify -->|outlier / greeting| respond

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

Sensitivity is **server-owned** (the LLM can never set or lower it): `L1` executes autonomously,
`L2`/`L3` return a plan the user must confirm (`L3` adds a second factor). Every action re-derives
its HTTP call at dispatch and rejects any LLM-supplied identifier (IDOR guard).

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

## Repository map

| Path | What |
|------|------|
| `src/copilot/nodes/` | The 9 graph nodes (classify · retrieve · generate · evaluate · manager · plan · guard · execute · respond) |
| `src/copilot/site_profile.py` · `profile_store.py` · `profile_drafter.py` | Per-site prompt framing + the draft→activate flow |
| `src/copilot/history.py` | Conversation-memory sanitize / inject / follow-up resolution |
| `src/copilot/actions.py` · `action_manifest.py` | Host-declared actions, sensitivity, IDOR guard |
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

## Tests & Docker

```sh
pytest -q                     # full suite (Docker build runs this as the CI gate)
docker compose up             # copilot + Postgres/pgvector
```

The builder stage bakes the ONNX embedding model *before* copying source, so
code edits reuse the cached model layer (no re-download, and a HuggingFace
outage can't block the gate) and the runtime image embeds with no network.

## Demo script — every gamer action via natural language

The full 16-action sweep used to test the steam-clone integration end-to-end
(2026-07-16, all passing). Log into the host as a **gamer** and type these into
the widget verbatim. L2 actions show a **Confirm** card; L3 actions ask for a
verification code — in dev mode the stub code is `000000`.

| # | Say this | Action | Level | What you'll see |
|---|----------|--------|-------|-----------------|
| 1 | `who am i?` | `whoami` | L1 | your profile, executed instantly |
| 2 | `show my profile` | `get_profile` | L1 | id / email / role / balance |
| 3 | `check my wallet balance` | `get_balance` | L1 | balance + recent transactions |
| 4 | `show me racing games in the store` | `list_games` | L1 | genre-filtered store search |
| 5 | `show details of Portal 2` | `get_game` | L1 | title resolved to its id server-side |
| 6 | `list my owned games` | `list_owned` | L1 | your library |
| 7 | `recommend me some games` | `get_recommendations` | L1 | personalized picks |
| 8 | `show me the community user directory` | `browse_directory` | L1 | public profiles |
| 9 | `show the community feed` | `list_feed` | L1 | recent posts |
| 10 | `show my direct message conversations` | `list_dms` | L1 | your DM threads |
| 11 | `update my bio to 'Testing the co-pilot'` | `update_social_profile` | L2 | Confirm card → bio updated |
| 12 | `get a download link for Wreckfest` | `get_download_link` | L2 | Confirm card → link (404 if the seed game has no uploaded file) |
| 13 | `redeem the game key ABCD-1234-EFGH` | `redeem_key` | L2 | Confirm card → clean 404 for an invalid key (error-path demo) |
| 14 | `change my email to alice@steamclone.test` | `update_profile` | L2 | Confirm card → 422 **with the validator's reason** (`.test` is a reserved TLD — error-surfacing demo; use a real domain to succeed) |
| 15 | `topup my wallet with 25` | `topup_wallet` | L3 | Verify card → code `000000` → balance +25 |
| 16 | `buy DiRT Rally` | `purchase_game` | L3 | title resolved → Verify card → code `000000` → game in library (409 if already owned) |

Notes for a smooth demo: #14 and #13 are *deliberate* failures showing how the
widget surfaces backend reasons; #16 needs a game the account doesn't own yet;
follow-ups like "how much does it cost?" after #5 exercise conversation memory.

See `helpdesk-vault/` for the deep-dive wiki (architecture, security model, RAG pipeline, per-feature concepts).
