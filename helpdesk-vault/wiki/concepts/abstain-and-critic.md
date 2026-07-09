---
type: concept
tags: [abstain, critic, evaluate, manager, fail-open, bounded-loop, rag]
updated: 2026-07-09
status: current
sources: ["src/copilot/nodes/retrieve.py", "src/copilot/nodes/generate.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/manager.py", "src/copilot/config.py"]
---

# Abstain and the Critic Loop

**TL;DR:** The co-pilot would rather say nothing than hallucinate. It abstains in **two layers** (a
deterministic retrieval-score floor *before* any LLM call, then a generation-time `<ABSTAIN>`
sentinel), and it second-guesses its own answers with a **bounded** critic loop (evaluate scores,
manager decides send / regenerate / abstain and owns the attempt counter). A key diagnostic: an
answered-abstain is a *different signal* from `needs_clarification`.

## Layer 1 — the deterministic retrieval floor (before any LLM call)

`retrieve_node` (`src/copilot/nodes/retrieve.py:14`) is pure, deterministic top-K retrieval reading
**only** `message`. If the knowledge index returns nothing, or nothing clears the `KB_MIN_SCORE`
floor, the node abstains **in code, before any LLM call is made**: it sets `status = "answered"`
and `answer = ABSTAIN_ANSWER`. This is the cheapest and most reliable guard — no model is ever
asked to reason about context that does not exist. The `_after_retrieve` router
([[wiki/architecture/agent-graph]]) sees the already-set `answered` status and routes straight to
`respond`, skipping generation entirely.

## Layer 2 — the generation `<ABSTAIN>` sentinel

If retrieval did clear the floor, `generate_node` (`src/copilot/nodes/generate.py:59`) does strict
extractive QA reading **only** `message` + `rag_results`. Its system prompt instructs the model to
answer from the CONTEXT only and, if the context cannot answer, to output exactly `<ABSTAIN>`. When
the model returns `<ABSTAIN>` (or an empty string), the node abstains; otherwise it emits the
answer plus citations. The prompt carries **no tool schema** (prompt-injection containment — see
[[wiki/security/guardrails]]).

## The critic loop

For answers that are neither strong-score-skipped nor already abstained, a two-node critic loop
scores the draft and decides its fate. The loop is `generate → evaluate → manager → generate`, and
it is **bounded by the manager**, not by any recursion limit — see [[wiki/architecture/agent-graph]].

### evaluate — the critic (fails open)

`evaluate_node` (`src/copilot/nodes/evaluate.py:56`) is an async second LLM call reading **only**
`message` / `rag_results` / `answer`. It asks for a strict JSON verdict
`{answerable, groundedness (1-5), relevance (1-5), reason}`.

- **Fail-open on any error.** If the critic call or its JSON parse fails, the node returns
  `_FAIL_OPEN_VERDICT` `{answerable: True, groundedness: 5, relevance: 5, reason:
  "critic_error_fail_open"}` — an infra hiccup in the *optional* critic must not block a
  legitimate answer.
- **Fail-opens are distinguishable.** It logs an `eval_error` line with
  `reason=critic_parse_or_infra_error (<type>)` and the correlation id, so a fail-open pass can be
  told apart from a genuine high-score pass in the logs. See [[wiki/llm/failure-modes]].
- **`max_tokens` is deliberately NOT pinned low.** An earlier version hardcoded a 120-token cap;
  verbose critics blew through it, truncated their JSON, and every verdict became an unparseable
  fail-open. Leaving `max_tokens` unpinned (fixed 2026-07-08) let the critic actually finish.
- **Why fail-open is safe here:** the layer-1 `KB_MIN_SCORE` floor already gated before generation,
  so the critic is a *second* opinion, not the only line of defense.

### manager — deterministic, bounds the loop

`manager_node` (`src/copilot/nodes/manager.py:39`) is synchronous, uses **no LLM**, and is what
makes the loop provably terminate.

- **`_clamp_int`** (`src/copilot/nodes/manager.py:30`) maps any non-int, bool, or out-of-`[1,5]`
  value to **0 (FAIL)**. A malformed or adversarial verdict "can never pass by omission or type
  confusion" — omitting a score fails the answer rather than defaulting it high.
- **The bar:** `above = answerable and groundedness >= EVAL_MIN and relevance >= EVAL_MIN`.
- **Decisions:**
  - `send` — when `above`.
  - `regenerate` — when below bar **and** `eval_attempts < EVAL_MAX_ATTEMPTS`; the manager
    **increments `eval_attempts` itself**, never recomputing it from critic output. This is the
    single fact that makes the loop bounded.
  - `abstain` — when below bar and attempts are exhausted; sets `status = "answered"` +
    `ABSTAIN_ANSWER`. Note it is **deliberately NOT `needs_clarification`** (see the diagnostic
    below).
- It logs an `eval_decision` line with the decision, the scores, the attempt count, and the
  correlation id.

On a `regenerate`, the loop returns to `generate`, which appends the critic's `reason` — first
`_sanitize_reason`'d and labeled as a system note — so the model can improve without the reason
ever being treated as user input ([[wiki/security/guardrails]]).

## EVAL_* configuration knobs

From `src/copilot/config.py` (see [[wiki/ops/configuration]]):

| Knob | Default | Effect |
|---|---|---|
| `EVAL_ENABLED` | `true` | Master switch; when false, `_after_generate` skips straight to respond. |
| `EVAL_MIN` | `3` | The minimum groundedness and relevance score to pass. |
| `EVAL_MAX_ATTEMPTS` | `1` | Regeneration budget, **clamped to `[0, 3]`**; the loop's hard bound. |
| `EVAL_STRONG_SCORE` | `0.75` | If the top retrieval score clears this, skip the critic entirely. |
| `EVAL_MODEL` | `""` → base model | Which model runs the critic. |

Because `_after_generate` calls `load_config()` at invoke time, changing `EVAL_ENABLED` /
`EVAL_STRONG_SCORE` takes effect without rebuilding the graph.

## ABSTAIN_ANSWER

Both abstain layers and the manager's exhausted-loop abstain emit the same canonical
`ABSTAIN_ANSWER` text, under status `answered`. The client always sees a normal answered turn whose
body is the polite "I don't have that information" message — never an error and never a special
status.

## The key diagnostic: answered-abstain ≠ needs_clarification

These two look similar to a user ("I can't help with that") but are **different signals** with
different causes, and conflating them hides bugs:

- **`needs_clarification`** comes **only** from the classify→outlier lane
  ([[wiki/architecture/agent-graph]]): the request did not map to any action or answerable
  question, so the agent asks the user to rephrase. It is a *routing* outcome.
- **An answered abstain** comes from the knowledge path: retrieval was empty/below-floor (layer 1),
  or generation/critic could not ground an answer (layer 2 / manager). Status is `answered` with
  `ABSTAIN_ANSWER`. It is a *knowledge-coverage* outcome.

When triaging "the bot won't answer X", first check **which** signal fired: a `needs_clarification`
points at classification, an answered-abstain points at the knowledge base / retrieval floor.

## See also

- [[wiki/architecture/agent-graph]] — the routers and the bounded critic cycle
- [[wiki/architecture/state-and-results]] — the internal `eval*` keys respond never reads
- [[wiki/knowledge/rag-pipeline]] — retrieval, `KB_MIN_SCORE`, and citations
- [[wiki/security/guardrails]] — no-tool-schema QA prompts and critic-reason sanitization
- [[wiki/llm/failure-modes]] — distinguishable fail-open logging
- [[wiki/ops/configuration]] — the full `EVAL_*` knob reference
- [[overview]]
