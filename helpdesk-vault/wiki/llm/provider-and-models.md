---
type: llm
tags: [openrouter, openai-sdk, model-routing, retries, secrets, critic]
updated: 2026-07-09
status: current
sources: ["src/copilot/llm.py", "src/copilot/config.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py"]
---

# LLM Provider & Models — the OpenRouter seam

**TL;DR:** All model calls go through one thin module (`src/copilot/llm.py`) — the OpenAI
`AsyncOpenAI` SDK pointed at OpenRouter's `base_url`. Each role (answerer / classifier / critic)
can be routed to a **different model** via env vars, output is capped by `COPILOT_MAX_TOKENS`
(default 768) so unfunded keys still work, deterministic calls run at temperature 0, and transient
faults get a bounded 3-attempt retry. Two hard rules: **never log the messages array or the API
key**, and never retry a deterministic 402/401.

## The seam

`chat_completion(messages, temperature=0.0, max_tokens=None, model=None)`
(`src/copilot/llm.py:56`) is the single entry every node uses. `_get_client` (`llm.py:25`) builds
`openai.AsyncOpenAI(api_key=OPENROUTER_API_KEY, base_url="https://openrouter.ai/api/v1")`. Using the
OpenAI SDK against OpenRouter means the app speaks a standard chat-completions API while OpenRouter
brokers to whatever underlying provider serves the chosen model — a clean provider seam with one
call site to change.

## Per-role model routing

The three LLM roles are routed independently so the critic can run on a **different model family**
than the answerer, decorrelating their errors (a model rarely rubber-stamps a peer model's mistake
the way it would its own):

| Role | Env var | Fallback | Read at |
|------|---------|----------|---------|
| Answerer (generate) | `COPILOT_MODEL` | `openai/gpt-4o-mini` | `config.py:57` |
| Classifier | `CLASSIFY_MODEL` | empty → `COPILOT_MODEL` | `config.py:58` |
| Critic (evaluate) | `EVAL_MODEL` | empty → `COPILOT_MODEL` | `config.py:70` |

`classify_node` passes `model=cfg.classify_model or cfg.model` (`nodes/classify.py:70`);
`evaluate_node` passes `model=cfg.eval_model or None`, and a `None` model makes `chat_completion`
fall back to `_get_model()` = `COPILOT_MODEL` (`nodes/evaluate.py:71`). So an empty override always
resolves to the answerer model.

## Output cap and temperature

`_get_max_tokens` (`llm.py:37`) reads `COPILOT_MAX_TOKENS` (default **768**, non-int → 768). This
is env-tunable on purpose: OpenRouter rejects a request whose `max_tokens` exceeds what an
unfunded/free-tier key can afford, so lowering this ceiling keeps such keys working — see the 402
"affordability ceiling" in [[wiki/llm/failure-modes]]. Deterministic calls — classify, plan,
evaluate — run at **temperature 0** for stability.

## Retry policy

> **Note:** this retry policy ships with **round 5** and is currently on disk **uncommitted**
> (`git status` shows `src/copilot/llm.py` modified).

`chat_completion` retries up to `_MAX_ATTEMPTS = 3` (1 call + 2 retries, `llm.py:17`) with **linear
backoff** `_BACKOFF_SECONDS * attempt` (0.5 s, then 1.0 s; `llm.py:18`). `_is_retryable` (`llm.py:47`)
retries only:

- `MalformedCompletionError` — raised (`llm.py:21`) when a response has no `choices` (a flaky free
  provider route returns `choices=None`, which would otherwise `TypeError` on indexing);
- `openai.APIConnectionError` / `openai.APITimeoutError`;
- an exception whose `status_code` is in `_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504, 524}`.

**Deterministic failures are never retried** — a `402` (credit/affordability ceiling) or `401`
(auth) raises immediately, because retrying a spent or unfunded key just burns latency. If all
attempts are exhausted the last exception propagates.

## Secrets discipline

`llm.py` opens with the rule **"NEVER log the messages array or the API key."** The messages array
carries user content and retrieved knowledge; the key is a bearer credential. Errors are logged by
**exception type only** — a habit reinforced after a swallowed 402 once hid a real outage for hours
(see [[wiki/llm/failure-modes]]). This wiki is committed to a public repo, so no real key value ever
appears in a page, a log, or a test fixture.

## Future: per-role base_url

Today all roles share one `base_url`. `FUTURE.md` notes a planned evolution to a **per-role
`base_url`** so, e.g., the critic could run against a different provider entirely (not just a
different OpenRouter model) — further decorrelating failure and letting cost/latency be tuned per
role. The single-call-site design of `chat_completion` is what keeps that change small.

## See also

- [[wiki/llm/failure-modes]] — the observed OpenRouter free-tier failure catalog + defenses
- [[wiki/concepts/abstain-and-critic]] — how the critic (evaluate) consumes this seam
- [[wiki/architecture/agent-graph]] — the nodes that call `chat_completion`
- [[wiki/ops/configuration]] — every model / token env var
- [[overview]]
