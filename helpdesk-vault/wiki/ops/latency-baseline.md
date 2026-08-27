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

## Combined

Successful flows across both parts n=55: weighted mean ≈ 49.5 s, median ≈ 31 s. Gamer flows are faster
(mean ~44 s) than dev flows (~57 s) because dev flows include generation/chains.

## Where the time goes (single action request, dissected)

Classify prompt ≈ 1,700 tokens (32-tool catalog + site rules); the model emitted 1,123 chars of hidden
reasoning before a 261-char JSON verdict — 451 completion tokens at 17 tok/s = 26 s. Docs Q&A = two such
calls (classify + answer over RAG chunks).

## Levers (not applied)

1. Disable/cap the model's thinking for classify/narrate/answer calls (biggest win, est. 3–5×).
2. Role-filtered catalog in the classify prompt (dev sees ~10 tools, not 32).
3. Raise the steam-clone planner timeout (120 s) for Q&A/generate/chain, or stream.
4. Enum values in manifest arg descriptions (fixes the `length` 422 class of errors).
5. Avoid the tunnel for long calls (LAN/VPN) — removes the ~100 s cut.

Related: [[wiki/concepts/tool-chaining]], [[wiki/ops/docker-and-ci/compose]], [[wiki/security/guardrails/verification]].
