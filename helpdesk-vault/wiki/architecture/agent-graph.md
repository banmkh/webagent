---
type: architecture
tags: [langgraph, graph, routing, orchestration, critic-loop]
updated: 2026-07-15
status: current
sources: ["src/copilot/graph.py", "src/copilot/state.py"]
---

# Agent Graph — the LangGraph StateGraph

**TL;DR:** Every chat turn runs through one process-wide compiled LangGraph `StateGraph` of nine
nodes. A turn is classified into one of three lanes (action / question / outlier), and questions
may loop through a **bounded** generate→evaluate→manager critic cycle. The loop is bounded by the
manager node incrementing `eval_attempts` itself — never by LangGraph's `recursion_limit`.
`run_confirm` is a deliberately separate, non-graph entry point for executing a stored plan.

## The nine nodes

The graph is assembled in `build_graph` (`src/copilot/graph.py:103`). Each node reads and writes
fields of the shared [[wiki/architecture/state-and-results|CopilotState]] dict.

- **classify** (`classify_node`, `src/copilot/nodes/classify.py`) — the single LLM call that
  routes the turn. It asks the model for JSON `{category, intent, action_name, action_args}` and
  chooses one of three categories: `action` (the request clearly maps to exactly one registered
  action), `question` (answerable from the knowledge base), or `outlier` (neither). Its system
  prompt forbids the model from ever emitting an `*_id` field or any `sensitivity`/`risk` field —
  see [[wiki/security/sensitivity-model]]. On any exception it logs the exception **type only**
  and falls back to `outlier` (a silent swallow here once hid a hard 402 from the LLM provider).
  Two credit-resilience refinements sit around the LLM call (see [[wiki/llm/failure-modes]]):
  a **bare greeting short-circuits before the call** — a message that is wholly a greeting or
  sign-off ("hi", "hello there", "thanks") returns a friendly canned reply as an *answered* turn
  with **zero tokens**, so greetings work even when the classify LLM is unreachable; and the call
  carries its **own small output cap** (`COPILOT_CLASSIFY_MAX_TOKENS`, default 64) separate from
  the answer budget, so classification survives a lower affordability ceiling than a full answer.

- **build_plan** (`plan_node`, `src/copilot/nodes/plan.py:13`) — synchronous; it **never**
  dispatches. It validates the classified action against the registry, looks up its
  server-authoritative sensitivity, and assembles the `plan` dict. The node is registered under
  the name `build_plan` (not `plan`) to avoid colliding with the `plan` key in state
  (`src/copilot/graph.py:110`). See [[wiki/concepts/actions-and-adapters]].

- **guard** (`guard_node`, `src/copilot/nodes/guard.py:13`) — synchronous; maps the plan's
  sensitivity to a routing decision via `guardrails.evaluate`: L1 → execute, L2 →
  needs_confirmation, L3 → needs_verification. See [[wiki/security/guardrails]].

- **execute** (`execute_node`, `src/copilot/nodes/execute.py:13`) — asynchronous; the **only**
  node that dispatches, and only for L1 (autonomous) actions. It **re-derives** the `HTTPCall`
  from the stored `(action_name, action_args)` rather than trusting any stored method/path/body,
  then calls the execution adapter.

- **respond** (`respond_node`, `src/copilot/nodes/respond.py:34`) — synchronous; the single exit.
  It assembles the final `AgentResult` for whatever status the path produced and writes
  `agent_result_dict`. It **never reads** the internal `eval*` keys.

- **retrieve** (`retrieve_node`, `src/copilot/nodes/retrieve.py:14`) — synchronous, purely
  deterministic top-K retrieval. It reads **only** `message` (never `host_context`). On empty or
  below-floor results it abstains **in code, before any LLM call** — see
  [[wiki/concepts/abstain-and-critic]].

- **generate** (`generate_node`, `src/copilot/nodes/generate.py:59`) — asynchronous, strict
  extractive QA over the retrieved context. Its prompt carries **no action catalog or tool
  schema**, so even a malicious corpus chunk has nothing to invoke. It emits `<ABSTAIN>` when the
  context cannot answer.

- **evaluate** (`evaluate_node`, `src/copilot/nodes/evaluate.py:56`) — asynchronous critic. A
  second LLM call that scores the drafted answer as strict JSON and **fails open** on any error.

- **manager** (`manager_node`, `src/copilot/nodes/manager.py:39`) — synchronous, deterministic, no
  LLM. It clamps the critic's verdict, decides send / regenerate / abstain, and **increments its
  own `eval_attempts`**, which is what makes the critic loop provably bounded.

## Edges

Direct edges and conditional edges (`src/copilot/graph.py:118`):

```
START            → classify
classify         → (router _after_classify)  → build_plan | retrieve | respond
build_plan       → guard
guard            → (router _after_guard)      → execute | respond
execute          → respond
retrieve         → (router _after_retrieve)   → generate | respond
generate         → (router _after_generate)   → evaluate | respond
evaluate         → manager
manager          → (router _after_manager)    → generate | respond
respond          → END
```

## The five routing functions

Each conditional edge is driven by a pure Python router that reads state and returns the next node
name.

1. **`_after_classify`** (`src/copilot/graph.py:60`): `category == "action"` → `build_plan`;
   `category == "question"` → `retrieve`; anything else (outlier) → `respond`.

2. **`_after_retrieve`** (`src/copilot/graph.py:68`): if `retrieve_node` already set
   `status == "answered"` (its in-code abstain on empty/low-score retrieval) → `respond`;
   otherwise → `generate`.

3. **`_after_generate`** (`src/copilot/graph.py:75`): calls `load_config()` **at invoke time** so
   that `EVAL_ENABLED` / `EVAL_STRONG_SCORE` changes take effect without rebuilding the graph. If
   `eval_enabled` is false → `respond`. Otherwise it takes the maximum `score` across
   `rag_results`; if that top score `>= eval_strong_score` the retrieval was strong enough to skip
   the critic → `respond`; else → `evaluate`.

4. **`_after_manager`** (`src/copilot/graph.py:85`): `generate` when the manager set
   `eval_decision == "regenerate"`, otherwise `respond`.

5. **`_after_guard`** (`src/copilot/graph.py:89`): if a terminal status
   (`needs_clarification` or `refused`) was already set by `plan_node` → `respond`; if
   `guard_decision` is `None` → `respond`; if the decision's `route == "execute"` → `execute`;
   otherwise → `respond` (confirmation / verification are surfaced by respond, not dispatched).

## The bounded critic cycle

The `generate → evaluate → manager → generate` loop is compiled **unconditionally** into the one
process-wide graph. What keeps it from running forever is **not** LangGraph's `recursion_limit` —
it is the manager node. On each pass the manager compares the clamped verdict against `EVAL_MIN`;
if the answer is below bar and `eval_attempts < EVAL_MAX_ATTEMPTS`, it emits `regenerate` **and
increments `eval_attempts` itself** (never recomputing the counter from critic output). Once
attempts are exhausted the manager emits `abstain` instead. Because the counter is monotonic and
manager-owned, the number of regenerations is provably bounded by `EVAL_MAX_ATTEMPTS` (clamped to
`[0, 3]`). Full mechanics: [[wiki/concepts/abstain-and-critic]].

## Mermaid diagram

```mermaid
flowchart TD
    START([START]) --> classify
    classify -->|action| build_plan
    classify -->|question| retrieve
    classify -->|outlier| respond
    build_plan --> guard
    guard -->|route==execute| execute
    guard -->|confirm / verify / terminal| respond
    execute --> respond
    retrieve -->|already abstained| respond
    retrieve -->|has results| generate
    generate -->|eval disabled or strong score| respond
    generate -->|needs critic| evaluate
    evaluate --> manager
    manager -->|regenerate| generate
    manager -->|send / abstain| respond
    respond --> END([END])
```

## Singleton compile, run_chat, and the separate run_confirm

`build_graph` calls `g.compile()` once. `get_graph` (`src/copilot/graph.py:155`) lazily caches the
compiled graph in a module global `_GRAPH`, so the whole process shares a single compiled instance.

**`run_chat`** (`src/copilot/graph.py:163`) is the async entry for a chat turn. It `ainvoke`s the
graph, reads `agent_result_dict` out of the final state, converts it back to an `AgentResult` via
`_dict_to_agent_result` (`src/copilot/graph.py:176`, defaulting `status` to `REFUSED` if missing),
and returns the tuple `(result, final_state)` so the caller can persist a plan when the status is
`needs_confirmation` / `needs_verification`. See [[wiki/architecture/http-api]] for how
`_run_chat_and_persist` uses that tuple.

**`run_confirm`** (`src/copilot/graph.py:202`) is a deliberately **separate, non-graph** async
entry for the second half of a two-step action: executing a plan the user has since confirmed. It
does not re-enter the StateGraph. Its five invariants — L3 verify-before-claim (a failed verify is
retryable and does **not** consume the plan), atomic single-use claim, HTTPCall always re-derived
from the stored action rather than any stored method/path/body, non-downgradable sensitivity read
from the registry, and a hard refuse of L3 outside dev mode — are documented step by step in
[[wiki/security/guardrails]].

## See also

- [[wiki/architecture/state-and-results]] — the `CopilotState` fields these nodes exchange
- [[wiki/architecture/http-api]] — how `run_chat` / `run_confirm` are invoked over HTTP
- [[wiki/concepts/abstain-and-critic]] — the two-layer abstain and the bounded critic loop
- [[wiki/security/guardrails]] — guard routing and `run_confirm`'s invariants
- [[wiki/concepts/actions-and-adapters]] — the action registry `build_plan` and `execute` use
- [[overview]]
