---
type: llm
tags: [openrouter, free-tier, failure-modes, retries, critic, classify, ops]
updated: 2026-07-15
status: current
sources: ["src/copilot/llm.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/generate.py"]
---

# LLM Failure Modes — the OpenRouter free-tier catalog

**TL;DR:** Running on OpenRouter free/unfunded keys surfaced a specific catalog of failures —
a 402 "affordability ceiling" that *shrinks* with use, a hard 50-requests/day cap on `:free`
models, and flaky provider routes that return 429s, `choices=None` bodies, or reasoning-wrapped
non-JSON. Each maps to a known downstream symptom, and each has a shipped or queued defense. This
page is a live ops record (verified 2026-07-08 during a steam-clone integration test), not theory.

## The failures (observed live)

### (a) The 402 affordability ceiling — and it shrinks

Paid models on an **unfunded** key hit a 402 whose message is
`"requested up to X tokens, but can only afford Y"`. The affordable ceiling **collapses with use**:
across one day it was observed dropping `1014 → 688 → 348 → 230 → 167` tokens. Mitigation is
`COPILOT_MAX_TOKENS` (see [[wiki/llm/provider-and-models]]), but chasing a ceiling that keeps
falling is a losing game — the real fix is funding the key.

### (b) The 50/day free-model cap

`:free`-suffix models enforce a hard **50 requests/day** cap (`X-RateLimit-Limit: 50`, resets
midnight UTC). Buying $10 of credit raises it to 1000/day. Note both paths — unfunded paid models
(a) and `:free` models (b) — can exhaust the **same key on the same day** by different mechanisms.

### (c) Flaky free provider routes

Free provider routes are intermittently broken. Observed at worst **~1 in 5 turns degraded**:

- intermittent **429s**;
- **malformed bodies with `choices=None`** — which would `TypeError` on indexing before the
  `MalformedCompletionError` guard added in `llm.py`;
- **reasoning-wrapped or empty content** that breaks strict-JSON parsing in classify/evaluate.

### (g) Verdict flip-flop at temperature 0

Even at temperature 0 the critic's verdict **flip-flops across turns**, because OpenRouter may route
identical requests to different underlying providers/quantizations of the "same" model — there is no
single deterministic backend to pin.

## Downstream symptom map

Because each node degrades differently, the *user-visible* symptom tells you *which* LLM call failed:

| Failed call | Node behavior | User sees |
|-------------|---------------|-----------|
| **classify** | logs exception type, falls back to `outlier` | `needs_clarification` — "I didn't understand your request…" |
| **evaluate** (critic) | **fails open** (verdict accepted) + `eval_error` log | the drafted answer, unfiltered |
| **generate** | emits abstain | the `ABSTAIN_ANSWER` string |

**Key diagnostic:** `needs_clarification` comes **only** from classify/outlier. If the corpus is
simply *empty*, retrieval abstains in code and the user gets an **answered abstain**, not a
clarification prompt (see [[wiki/knowledge/rag-pipeline]] / [[wiki/concepts/abstain-and-critic]]).
So a clarification message points at classify, not at retrieval.

> **Greeting caveat (shipped).** A message that is wholly a greeting or sign-off now
> short-circuits **before** the classify LLM call to a friendly *answered* reply, so a bare "hi"
> no longer yields the cold "I didn't understand" clarification. This also means greetings keep
> working during a full classify outage (they never touch the LLM). When triaging, remember: only
> a *non-greeting* that still returns `needs_clarification` implicates a classify failure — a
> greeting returning the friendly reply is the healthy path, not a swallowed error.

## Two bugs worth remembering

### (e) The critic-truncation bug (fixed)

The critic call once had a hardcoded `max_tokens=120`. Verbose verdict JSON was truncated
mid-string, so parsing failed and the manager **constantly failed open** — the critic was
effectively disabled without any error. Fixed **2026-07-08 (commit `bbefb1a`)** by un-pinning
`max_tokens`. Lesson: a too-small output cap on a JSON-producing call is a silent correctness bug,
not just a truncated string.

### (f) The classify capability-question bias

Capability questions like *"Can I sign up as an admin?"* were misread as **actions**, found no
catalog match, and fell through to `outlier`. It is **model-dependent** — nemotron routed such
questions correctly, gemini did not. A classify prompt-rule fix (treat capability questions as
questions, not actions) is **queued for round 5**.

## Defenses — shipped and queued

**Shipped:**

- **Retry policy** — 3 attempts, linear backoff, retries 429/5xx/connection/malformed only; 402/401
  never retried. Full detail in [[wiki/llm/provider-and-models]].
- **`MalformedCompletionError` guard** — turns a `choices=None` `TypeError` into a typed, retryable
  error.
- **Exception-type-only logging** — after a swallowed 402 hid an outage for hours, error logs carry
  the exception *type*, never message bodies or keys.
- **`COPILOT_MAX_TOKENS`** — lets an operator sit under a low affordability ceiling.
- **Dedicated classify token budget** — `COPILOT_CLASSIFY_MAX_TOKENS` (default 64) caps the
  classify call *separately* from the answer budget. Because classify emits only a short JSON
  verdict, it can afford to run under a much lower affordability ceiling than a full answer — so
  routing keeps working after answers start hitting 402 (a). The cap is deliberately **64, not
  ~10**: it must fit `category` + `action_name` + `action_args`, respecting lesson (e) — a
  too-small cap on a JSON-producing call is a silent correctness bug, not a saving.
- **Greeting short-circuit** — a wholly-greeting message returns a friendly *answered* reply
  before any LLM call, so greetings cost zero tokens and survive a classify outage entirely.

**Queued (round 5):**

- `reasoning:exclude` request param, to stop reasoning-wrapped content from breaking strict-JSON
  parsing;
- safe response-shape logging (log the *shape* of a bad response, still never the content);
- the capability-question classify rule from (f).

**Standing debt:** rotate **and fund** the OpenRouter key — most of category (a)/(b) disappears once
the key is funded, which converts the whole class from "intermittent mystery" to "normal paid API".

> No actual key value ever appears in this wiki, in logs, or in fixtures — the repo is public.

## See also

- [[wiki/llm/provider-and-models]] — the client, model routing, and retry policy
- [[wiki/concepts/abstain-and-critic]] — fail-open critic + two-layer abstain
- [[wiki/knowledge/rag-pipeline]] — why an empty corpus abstains instead of clarifying
- [[wiki/architecture/agent-graph]] — the classify / generate / evaluate nodes
- [[overview]]
