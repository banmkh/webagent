---
type: llm
tags: [openrouter, free-tier, failure-modes, retries, critic, classify, ops]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/generate.py"]
---

# LLM Failure Modes — the OpenRouter free-tier catalog

**TL;DR:** OpenRouter free/unfunded keys surfaced a catalog of failures — each maps
to a downstream symptom and a shipped or queued defense. A live ops record
(verified 2026-07-08), not theory.

## The failures (observed live)

- [[wiki/llm/failure-modes/affordability-ceiling]] — (a) the 402 that shrinks with use.
- [[wiki/llm/failure-modes/free-model-cap]] — (b) the hard 50/day `:free` cap.
- [[wiki/llm/failure-modes/flaky-provider-routes]] — (c) 429s, `choices=None`, non-JSON.
- [[wiki/llm/failure-modes/verdict-flip-flop]] — (g) verdict unstable at temp 0.

## Triage

- [[wiki/llm/failure-modes/downstream-symptom-map]] — symptom → failed node.
- [[wiki/llm/failure-modes/greeting-short-circuit]] — a healthy greeting is not an error.

## Two bugs worth remembering

- [[wiki/llm/failure-modes/critic-truncation-bug]] — (e) `max_tokens=120` silently disabled the critic.
- [[wiki/llm/failure-modes/classify-capability-bias]] — (f) "Can I X?" misread as an action.

## Defenses

- [[wiki/llm/failure-modes/defenses-shipped]] — retry, guards, logging, token budgets.
- [[wiki/llm/failure-modes/defenses-queued]] — round-5 items + fund-the-key debt.

## See also

- [[wiki/llm/provider-and-models]] — the client, model routing, and retry policy
- [[wiki/concepts/abstain-and-critic]] — fail-open critic + two-layer abstain
- [[wiki/architecture/agent-graph]] · [[wiki/knowledge/rag-pipeline]] · [[overview]]
