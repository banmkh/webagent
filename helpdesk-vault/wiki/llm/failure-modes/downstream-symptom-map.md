---
type: llm
tags: [failure-modes, classify, critic, ops]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/generate.py"]
---

# Downstream Symptom Map

Because each node degrades differently, the *user-visible* symptom tells you
*which* LLM call failed:

| Failed call | Node behavior | User sees |
|-------------|---------------|-----------|
| **classify** | logs exception type, falls back to `outlier` | `needs_clarification` — "I didn't understand your request…" |
| **evaluate** (critic) | **fails open** (verdict accepted) + `eval_error` log | the drafted answer, unfiltered |
| **generate** | emits abstain | the `ABSTAIN_ANSWER` string |

**Key diagnostic:** `needs_clarification` comes **only** from classify/outlier. If
the corpus is simply *empty*, retrieval abstains in code and the user gets an
**answered abstain**, not a clarification prompt (see
[[wiki/knowledge/rag-pipeline]] / [[wiki/concepts/abstain-and-critic]]). So a
clarification message points at classify, not at retrieval — with the greeting
caveat in [[wiki/llm/failure-modes/greeting-short-circuit]].

Part of [[wiki/llm/failure-modes]].
