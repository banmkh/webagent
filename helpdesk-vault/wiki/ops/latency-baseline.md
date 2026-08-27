---
type: ops
tags: [performance, latency, load-test, llm, gemma, tunnel, timeouts]
updated: 2026-08-27
status: current
sources: ["scratch loadtest.py (session 09eeb944, 2026-08-26/27)", "helpdesk-vault/log.md"]
---

# Latency baseline — full user flows through the helpdesk system (2026-08-26/27)

**TL;DR** — 100 real user flows (message → steam-clone `:8000` → planner `:8095` → in-process tool →
auto-confirm/verify → final answer), 10 request types × 10 runs, gamer + dev, 2 flows concurrent,
LLM = gemma-4-26B (llama.cpp, Q4, 4 slots) via a Cloudflare tunnel. **Simple actions: ~20–40 s
(mean 29 s). Anything that makes the model write prose (docs Q&A, store descriptions, chains): 90–160 s,
and it routinely hits the steam-clone 120 s planner timeout.** The bottleneck is the model's hidden
reasoning (300–1000 tokens per call at 17–25 tok/s), not the pipeline (greeting path = 0 s, tunnel RTT 0.3 s).

## Part 1 — 49 flows (2026-08-26, clean)

| Request type | n | ok | mean s | median s | min | max | 120 s timeouts |
|---|---|---|---|---|---|---|---|
| G3 gamer · show my wishlist (L1) | 3 | 3 | 20.5 | 20.2 | 18.4 | 22.9 | 0 |
| G5 gamer · add/remove wishlist (L2+confirm) | 8 | 8 | 19.5 | 19.2 | 14.0 | 25.6 | 0 |
| G4 gamer · find zombie games (L1 search) | 7 | 7 | 38.2 | 40.0 | 22.3 | 57.0 | 0 |
| D2 dev · show my uploaded games (L1) | 5 | 5 | 25.5 | 26.3 | 20.7 | 31.3 | 0 |
| D3 dev · create game (L2+confirm) | 6 | 6 | 37.2 | 32.8 | 25.8 | 65.1 | 0 |
| G1 gamer · "what is this site?" (docs Q&A) | 3 | 3 | 86.8 | 73.8 | 72.7 | 113.8 | 0 |
| G2 gamer · "how do I redeem a key?" (docs Q&A) | 4 | 3 | 105.6 | 102.4 | 99.2 | 115.2 | 1 |
| D1 dev · "how do I upload a game?" (docs Q&A) | 5 | 1 | 118.3 | — | — | — | 4 |
| D4 dev · generate store description (content LLM) | 4 | 2 | 161 | — | 158 | 164 | 2 |
| D5 dev · chain: intro then create | 4 | 0 | — | — | — | — | 4 |

Successful flows n=38: **mean 48.8 s, median 31.3 s**. Simple L1/L2 (29 flows): mean 28.8 s / median 25.8 s.
Docs Q&A (successful): mean 99 s. Timeouts: 11/49 (all Q&A, generate, chain). At 4 concurrent flows the
first probe had 3/8 timeouts, so 2 was used.

## Part 2 — 51 flows (2026-08-27, after a host reboot; DEGRADED)

27/51 flows hit `APITimeoutError` inside the planner's LLM client (surfacing to the user as
`needs_clarification` after ~50 s). The LLM server measured identical to the day before immediately
before and after (200 tokens in 7.9–9.6 s, 0/4 slots busy), so the cause was transient — most likely
the Cloudflare tunnel dropping long concurrent responses (free tunnels cut around 100 s). The 17
successful flows match part 1 (wishlist 17 s, create 34 s, Q&A 96–113 s, generate 163 s).
One additional real defect: a chain flow got **422** because the model set `length: "one-line"` for
`generate_game_content` — the catalog line does not tell the model the allowed values
(`short|medium|long`). Fix: carry enum/allowed values from the host schema into the manifest arg description.

## Run 3 — 100 flows after the user's llama.cpp hyperparameter change (2026-08-27)

Server now: `n_ctx 10240` over 4 slots (**≈2,560 tokens per slot**, was 70k), temp 1.0 / top_p 0.95 /
top_k 64 / min_p 0.05. Direct probe: the classify call dropped from 26.5 s / 451 tokens to **9–10 s /
287 tokens** (half the hidden reasoning, ~32 tok/s). But the reduced context bit hard in the full run:

| Request type | n | ok | mean s | median | 120 s 504s | masked LLM timeouts |
|---|---|---|---|---|---|---|
| G3 wishlist (L1) | 10 | 6 | 18.4 | 18.6 | 0 | 4 |
| G5 wishlist add/remove (L2) | 10 | 8 | 17.0 | 15.7 | 0 | 2 |
| G4 search zombie games (L1) | 10 | 8 | 46.1 | 42.0 | 0 | 2 |
| D3 create game (L2) | 10 | 5 | 31.3 | 29.2 | 0 | 5 |
| G1 docs Q&A | 10 | 3 | 96.7 | 87.8 | 4 | 3 |
| G2 docs Q&A | 10 | 0 | — | — | 5 | 5 |
| D1 docs Q&A | 10 | 2 | 101.0 | 101.0 | 5 | 3 |
| D4 generate description | 10 | 1 | 177 | — | 7 | 2 |
| D5 chain | 10 | 0 | — | — | 3 | 4 (+1 `length` 422) |
| O1 outlier (off-topic) | 10 | 10 | 46.1 | 50.4 | 0 | 0 (correctly clarified) |

Successful non-outlier flows n=33: mean 43.6 s / median 26.9 s; simple L1/L2 mean **28.6 s** (baseline 28.8)
— i.e. no end-to-end gain. Failures: 24 host 504s + 30 planner-side `APITimeoutError`s (surfacing as
`needs_clarification`); **14/50 failures in the first half vs 40/50 in the second** — a cascade.
Direct probe explains it: prompts above ~2.5k tokens (docs-Q&A answer with RAG chunks, chain callbacks,
long generate briefs) get HTTP 200 with `finish_reason=length` and empty content — the slot context is
silently exceeded, the model burns its whole budget on reasoning garbage, slots stay busy for minutes, and
everything behind them times out. **Recommendation: keep the new sampling/throughput settings, restore a
large context (e.g. `--ctx-size 32768` with 4 slots → 8k per slot, or fewer slots).**

## Combined (runs 1–2)

Successful flows across both parts n=55: weighted mean ≈ 49.5 s, median ≈ 31 s. Gamer flows are faster
(mean ~44 s) than dev flows (~57 s) because dev flows include generation/chains.

## Where the time goes (single action request, dissected)

Classify prompt ≈ 1,700 tokens (32-tool catalog + site rules); the model emitted 1,123 chars of hidden
reasoning before a 261-char JSON verdict — 451 completion tokens at 17 tok/s = 26 s. Docs Q&A = two such
calls (classify + answer over RAG chunks).

## Applied 2026-08-27 — `COPILOT_LLM_THINKING` + `COPILOT_LLM_STREAM` (`src/copilot/llm.py`)

Correction to run 3's diagnosis: `/slots` shows **10,240 tokens per slot**, so prompts were not
exceeding context. The real mechanism (stress probe: 6 long requests on 4 slots): the GPU's ~32 tok/s is
shared, queued/reasoning-heavy requests send no bytes for >100 s, and the Cloudflare quick tunnel
returns **HTTP 524 after ~125 s**; retries pile up and the second half of a run cascades. Two client-side
levers, both verified against the live server: `chat_template_kwargs.enable_thinking=false` → the
"Reply OK" probe returns 2 tokens with zero reasoning; `stream=true` → first bytes in 1.1 s. The client
now defaults to thinking OFF + streaming ON whenever `COPILOT_LLM_BASE_URL` points at a local backend
(env-overridable; OpenRouter untouched). Tests: `tests/test_llm_options.py`.

## Run 4 — 100 flows with thinking off + streaming (2026-08-27, same server params as run 3)

| Request type | ok/10 | mean s | median | min | max | 504s |
|---|---|---|---|---|---|---|
| G3 wishlist (L1) | 10 | 6.6 | 6.8 | 4.3 | 9.9 | 0 |
| G5 wishlist add/remove (L2+confirm) | 10 | 6.8 | 6.4 | 5.4 | 9.5 | 0 |
| G4 search zombie games (L1) | 10 | 6.9 | 5.9 | 4.8 | 11.2 | 0 |
| O1 outlier (off-topic → clarification) | 10 | 6.7 | 5.8 | 4.6 | 10.9 | 0 |
| D3 create game (L2+confirm) | 10 | 9.2 | 9.2 | 8.0 | 10.7 | 0 |
| G1 docs Q&A | 10 | 11.8 | 12.1 | 9.3 | 14.8 | 0 |
| D1 docs Q&A | 10 | 11.7 | 11.8 | 9.5 | 14.3 | 0 |
| G2 docs Q&A | 10 | 13.3 | 13.7 | 11.1 | 15.4 | 0 |
| D4 generate description (steam-clone content LLM) | 4 | 108 | 108 | 90 | 127 | 6 |
| D5 chain intro→create (needs the content LLM) | 0 | — | — | — | — | 10 |

**84/100 ok; successful flows mean 13.9 s / median 9.4 s** (was 48.8 / 31.3). Simple L1/L2: **7.4 s mean**
(was 28.8). Docs Q&A: **12.3 s mean** (was 99). Gamer 60/60 ok, mean 8.7 s. Zero planner-side LLM
failures; wall 28 min (was 59). The only failures left are the two dev flows that call steam-clone's own
`content_llm` (`generate_game_content`) — it still runs the same gemma with thinking on and no streaming
(90–127 s → tunnel 524 / host 504). Same two flags on their side should close that.

## Dev flows after both sides' fixes (2026-08-27, 20 flows)

Steam-clone applied thinking-off + streaming in `content_llm.py` (cb38ee0) and a retry-once on
`content_llm_bad_output` (5e33a13); helpdesk shipped enum args (PR #21). Result: **generate 10/10 ok, mean
21.6 s** (was 108 s, 4/10); **chain intro→create 9/10 ok, mean 49.7 s end-to-end incl. confirm** (was 0/10);
zero `length` 422s; the one failure was a `content_llm_bad_output` that survived the retry (~3 % of content
calls). Full-system picture now: simple actions ~7 s, docs Q&A ~12 s, generate ~22 s, chains ~50 s.

## Levers (remaining)

1. Disable/cap the model's thinking for classify/narrate/answer calls (biggest win, est. 3–5×).
2. Role-filtered catalog in the classify prompt (dev sees ~10 tools, not 32).
3. Raise the steam-clone planner timeout (120 s) for Q&A/generate/chain, or stream.
4. Enum values in manifest arg descriptions (fixes the `length` 422 class of errors).
5. Avoid the tunnel for long calls (LAN/VPN) — removes the ~100 s cut.

Related: [[wiki/concepts/tool-chaining]], [[wiki/ops/docker-and-ci/compose]], [[wiki/security/guardrails/verification]].
