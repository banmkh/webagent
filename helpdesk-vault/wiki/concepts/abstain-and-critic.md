---
type: concept
tags: [abstain, critic, evaluate, manager, fail-open, bounded-loop, rag]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/retrieve.py", "src/copilot/nodes/generate.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/manager.py", "src/copilot/config.py"]
---

# Abstain and the Critic Loop

**TL;DR:** The co-pilot would rather say nothing than hallucinate. It abstains in **two layers** (a deterministic retrieval-score floor *before* any LLM call, then a generation-time `<ABSTAIN>` sentinel), and it second-guesses its own answers with a **bounded** critic loop (evaluate scores; manager decides send / regenerate / abstain and owns the attempt counter). A key diagnostic: an answered-abstain is a *different signal* from `needs_clarification`.

- [[wiki/concepts/abstain-and-critic/retrieval-floor]] — layer 1: the deterministic `KB_MIN_SCORE` floor before any LLM call
- [[wiki/concepts/abstain-and-critic/abstain-sentinel]] — layer 2: the generation `<ABSTAIN>` sentinel
- [[wiki/concepts/abstain-and-critic/critic-loop]] — the `generate → evaluate → manager` loop, bounded by the manager
- [[wiki/concepts/abstain-and-critic/evaluate-critic]] — the fail-open critic and its distinguishable logging
- [[wiki/concepts/abstain-and-critic/manager-node]] — deterministic manager: `_clamp_int`, the bar, the bounded attempt counter
- [[wiki/concepts/abstain-and-critic/eval-config]] — the `EVAL_*` knob reference
- [[wiki/concepts/abstain-and-critic/abstain-answer]] — the canonical `ABSTAIN_ANSWER` turn
- [[wiki/concepts/abstain-and-critic/abstain-vs-clarification]] — answered-abstain vs. `needs_clarification` diagnostic

## See also

- [[wiki/architecture/agent-graph]] — the routers and the bounded critic cycle
- [[wiki/architecture/state-and-results]] — the internal `eval*` keys respond never reads
- [[wiki/knowledge/rag-pipeline]] — retrieval, `KB_MIN_SCORE`, and citations
- [[wiki/security/guardrails]] — no-tool-schema QA prompts and critic-reason sanitization
- [[wiki/llm/failure-modes]] — distinguishable fail-open logging
- [[wiki/ops/configuration]] — the full `EVAL_*` knob reference
- [[overview]]
