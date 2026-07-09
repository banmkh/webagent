---
slug: sess-b2-eval-critic
branch: feature/sess-b2
status: shipped
---

# Plan — Groundedness/Relevance Critic Loop (L1 question path, slice 3)

Implementation contract for TASK.md (worktree B, `feature/sess-b2`). Synthesized from the two
DISCUSS perspectives (architecture + robustness/security), which converged. Baseline: `pytest` =
**107 passed**. Shipped: **144 passed** (107 + 37 new/changed). Mirrors Mavera
`helpdesk-agent-eval` evaluate/manager nodes, but abstain follows OUR TASK.md (status `answered`
+ `ABSTAIN_ANSWER`), not Mavera's `needs_clarification`. All gates PASS (code review found + we
fixed one CRITICAL — non-dict critic JSON crash; re-review/security/QA/evaluate all PASS).

## Completion checklist
- [x] `nodes/evaluate.py` — critic LLM call, strict JSON, fail-open + audit log
- [x] `nodes/manager.py` — deterministic send/regenerate/abstain, defensive score parsing
- [x] `nodes/generate.py` — repair guidance on regenerate (no new node)
- [x] `graph.py` — bounded generate→evaluate→manager cycle, runtime EVAL_ENABLED + strong-score gate
- [x] `config.py` — EVAL_* settings + hard clamp on EVAL_MAX_ATTEMPTS
- [x] `state.py` — eval / eval_attempts / eval_decision
- [x] tests green (107 existing + 37 new = 144); reviews at [`sess-b2-eval-critic-reviews/`](./sess-b2-eval-critic-reviews/)

## Post-review fix (code review CRITICAL)
A valid-but-non-dict critic JSON (`[1,2,3]`, `true`, `null`, …) passed the old `_extract_json`
without raising, so evaluate didn't fail-open and `manager_node` crashed on `.get()`. Fixed by
hoisting the parser to a shared `src/copilot/jsonutil.py` `extract_json` that **enforces a JSON
object** (non-dict → ValueError → evaluate fail-open), plus a belt-and-suspenders
`isinstance(ev, dict)` guard in manager and regression tests. This also resolved the design
review's MEDIUM (cross-node private import `classify._extract_json`). `classify.py` now imports
the shared helper (its behavior is unchanged — non-object → outlier via its existing except).

## Design decisions (locked in DISCUSS)
1. **Single compiled graph, runtime gate.** `get_graph()` is a process-wide singleton and tests
   flip `EVAL_ENABLED`/`EVAL_MAX_ATTEMPTS` per-case via env — so build the cycle unconditionally
   and choose behavior in a conditional edge that calls `load_config()` at invoke time. Conditional
   *building* would freeze topology on first `get_graph()` and make tests order-dependent.
2. **Boundedness is a state counter, not LangGraph recursion_limit.** `manager` increments
   `eval_attempts` on the regenerate branch; it emits `regenerate` only while
   `eval_attempts < eval_max_attempts`. After the ceiling it can no longer choose regenerate →
   forced to send/abstain → respond → END. recursion_limit is only a backstop (it throws, not a
   clean abstain). The counter lives in state and is incremented in the node — never recomputed
   from critic output (which the critic could manipulate).
3. **Fail-open critic** (error → treated as pass) is correct for this action-free path *because*
   `retrieve_node`'s deterministic `min_score` floor already gates before generation — the critic
   is a second opinion, not the only gate. Fail-closed would drop availability on every transient
   OpenRouter blip. The audit log line is **non-negotiable** and must distinguish "critic infra
   failure" from "critic said pass" so fail-open can be alarmed operationally. (Do NOT carry this
   reasoning to any future L2/L3/action-adjacent critic — there fail-closed is mandatory.)
4. **Defensive score parsing in `manager`** (security-flagged, blocking-but-trivial): missing /
   wrong-typed / out-of-range keys default to the FAIL value, never pass. `answerable` →
   `bool` default `False`; `groundedness`/`relevance` → int coerced, out-of-range/non-int → `0`.
   A `{"answerable": true}` with no groundedness key must NOT pass the threshold.
5. **Repair guidance stays inside `generate_node`** (no extra node): if `eval_attempts > 0` and
   `eval.reason` present, append a clearly-labeled system note ("A prior attempt was rejected by
   review: <reason>. Ground every claim strictly in CONTEXT.") — length-clamped (≤300 chars),
   control-chars stripped, injected as a developer/system note, never concatenated as user text.
6. **No `respond.py` / `result.py` change.** send and abstain both terminate as `status=answered`
   with `answer`/`citations` already handled. `eval*` fields are internal and MUST NOT reach the
   client — `reason` never merged into `answer` or `citations`. (Adding eval scores to
   `AgentResult` would be scope creep — TASK.md does not ask to surface them.)
7. **Nodes read only `message` + `rag_results` (+ `eval`)** — never `host_context`/`session_ref`.
   The critic prompt builder must NOT import `actions.catalog()` (unlike classify.py) and carries
   no tool/function schema. All nodes return merged state (`{**state, ...}`) so `rag_results`/
   `citations` survive the regenerate pass.
8. **No new module for JSON/audit** (Mavera has `decode_json`/`audit`; we don't). Reuse the robust
   JSON-extraction approach from `classify.py` (`_extract_json`); emit the fail-open audit line via
   `logging` (module logger, no secrets, include correlation_id if available).

## Target files & sequenced steps

### Step 1 — config (`config.py`)
Add to frozen `Config` (with defaults preserving existing call sites) + `load_config()`:
- `eval_enabled: bool = True`  (`EVAL_ENABLED`, parsed like `dev_mode`: false/0 → False)
- `eval_model: str = ""`       (`EVAL_MODEL`; empty → fall back to `model` so critic still runs)
- `eval_min: int = 3`          (`EVAL_MIN`)
- `eval_max_attempts: int = 1` (`EVAL_MAX_ATTEMPTS`) — **hard-clamped to `[0, 3]`** at load time
  so a misconfigured env var can't turn the loop into a cost-DoS.
- `eval_strong_score: float = 0.75` (`EVAL_STRONG_SCORE`)
Update the module docstring key list. No change to `validate_config`.

### Step 2 — state (`state.py`)
Add: `eval: dict[str, Any]` (critic verdict), `eval_attempts: int`, `eval_decision: str`. Comment
that these are INTERNAL — never serialized into `agent_result_dict`.

### Step 3 — `nodes/evaluate.py` (new)
- `_SYSTEM_PROMPT`: strict critic instruction, JSON-only, defining answerable/groundedness/
  relevance/reason (mirror Mavera wording). No action catalog, no tool schema.
- `_FAIL_OPEN_VERDICT = {"answerable": True, "groundedness": 5, "relevance": 5, "reason": "critic_error_fail_open"}`.
- `evaluate_node(state)`: build user content from `message` + `rag_results` (reuse the CONTEXT
  block style from generate.py) + candidate `answer`. Call
  `llm.chat_completion(messages, temperature=0.0, max_tokens=~120, model=cfg.eval_model or None)`.
  Parse with the classify-style `_extract_json`. On ANY exception (infra or parse) →
  `logging` audit line (reason=critic_parse_or_infra_error, correlation_id) + return
  `{**state, "eval": _FAIL_OPEN_VERDICT}`. Success → `{**state, "eval": verdict}`.

### Step 4 — `nodes/manager.py` (new)
- Deterministic, NO LLM. `manager_node(state)`:
  - `ev = state.get("eval", {})`; parse defensively (per decision 4):
    `answerable=bool(ev.get("answerable", False))`,
    `groundedness=_clamp_int(ev.get("groundedness"))`, `relevance=_clamp_int(ev.get("relevance"))`
    where `_clamp_int` returns 0 for non-int/out-of-range, else the value.
  - `above = answerable and groundedness >= cfg.eval_min and relevance >= cfg.eval_min`.
  - `attempts = state.get("eval_attempts", 0)`.
  - `send` (above) → `{**state, "eval_decision": "send"}`.
  - `regenerate` (not above and attempts < cfg.eval_max_attempts) →
    `{**state, "eval_decision": "regenerate", "eval_attempts": attempts + 1}`.
  - `abstain` (not above and attempts exhausted) → `{**state, "eval_decision": "abstain",
    "status": STATUS_ANSWERED, "answer": ABSTAIN_ANSWER, "citations": []}` (per TASK.md).
  - Emit an audit log line with the decision + scores.

### Step 5 — `nodes/generate.py` (edit)
Add repair guidance: if `state.get("eval_attempts", 0) > 0` and a sanitized `eval.reason` exists,
append the labeled repair note to the system prompt (decision 5). Length-clamp + strip control
chars in a tiny local helper. No signature change; still returns `{**state, ...}`.

### Step 6 — graph (`graph.py`)
- Import `evaluate_node`, `manager_node`. Register nodes `evaluate`, `manager`.
- Replace `g.add_edge("generate", "respond")` with:
  - `g.add_conditional_edges("generate", _after_generate, {"evaluate": "evaluate", "respond": "respond"})`
  - `g.add_edge("evaluate", "manager")`
  - `g.add_conditional_edges("manager", _after_manager, {"generate": "generate", "respond": "respond"})`
- `_after_generate(state)`: `cfg = load_config()`; `if not cfg.eval_enabled: return "respond"`;
  compute `top = max((r.get("score", 0) for r in state.get("rag_results", [])), default=0)`;
  `if top >= cfg.eval_strong_score: return "respond"`; else `return "evaluate"`.
- `_after_manager(state)`: `"generate" if state.get("eval_decision") == "regenerate" else "respond"`.
- Update the module docstring: chat-graph diagram + the "verified node names" list to include
  `evaluate`, `manager` (no collision with `eval`/`eval_attempts`/`eval_decision`).

### Step 7 — tests (`tests/test_eval_critic.py` new + `tests/test_graph.py` updates)
Deterministic, offline. Mock `chat_completion` for BOTH answerer and critic via a single
`copilot.llm.chat_completion` patch with a `side_effect` routing on system-prompt content
(critic prompt vs generate prompt) — same idiom slice 2 used. Fake embedder injected via the
existing `kb_index` fixture.
- **evaluate**: valid JSON → verdict on state; malformed/garbage → fail-open verdict + no raise;
  infra error (side_effect raises) → fail-open.
- **manager thresholds**: scores ≥ min → send; below → regenerate (attempts<max) → then abstain
  (attempts exhausted) with `answer==ABSTAIN_ANSWER`, `citations==[]`.
- **defensive parsing**: `{"answerable": true}` (missing groundedness) → NOT send; out-of-range /
  wrong-type ints → treated as 0 → not send.
- **bounded regenerate**: a critic mocked to ALWAYS score low regenerates exactly
  `EVAL_MAX_ATTEMPTS` times then abstains — assert the answerer was called exactly
  `1 + EVAL_MAX_ATTEMPTS` times (never more).
- **strong-score short-circuit**: top rag score ≥ EVAL_STRONG_SCORE → critic LLM never called
  (assert only the generate + classify calls happened, no critic call).
- **EVAL_ENABLED=false**: path is retrieve→generate→respond; evaluate/manager never invoked;
  answer identical to pre-critic behavior.
- **no leak**: assert the `/v1/chat`-shaped result dict (or AgentResult.to_dict()) has no
  `eval`/`reason`/`eval_decision` keys.
- Add EVAL_MAX_ATTEMPTS clamp test in config tests if a config test module exists (else in the
  new file).

## Risks & mitigations
- **Unbounded cycle** → counter enforced in manager + config clamp `[0,3]`; test asserts exact
  call count.
- **Malformed critic silently passes** → defensive defaults to FAIL + explicit test.
- **Singleton graph frozen across tests** → runtime gate in `_after_generate`, not build-time.
- **Partial state return drops rag_results/citations** → every node returns `{**state, ...}`.
- **reason leaking to client** → no respond/result change; explicit no-leak test.

## Rollback
Fully additive + flag-gated. Revert = drop `evaluate.py`/`manager.py`, restore
`g.add_edge("generate","respond")`, remove EVAL_* config/state/generate hunks and the new tests.
`EVAL_ENABLED=false` already yields the pre-slice path if a fast disable is needed.

## Out of scope (documented seams)
Real second embedding model, DB persistence, dynamic crawl/sitemap sync. Surfacing eval scores to
the client (not requested). A future L2/L3/action-adjacent critic would require fail-CLOSED.
