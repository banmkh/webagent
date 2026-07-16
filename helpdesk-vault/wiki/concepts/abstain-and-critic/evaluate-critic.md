---
type: concept
tags: [critic, evaluate, fail-open, llm, failure-modes]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/evaluate.py"]
---

# evaluate — the critic (fails open)

`evaluate_node` (`src/copilot/nodes/evaluate.py:56`) is an async second LLM call reading **only** `message` / `rag_results` / `answer`. It asks for a strict JSON verdict `{answerable, groundedness (1-5), relevance (1-5), reason}`.

- **Fail-open on any error.** If the critic call or its JSON parse fails, the node returns `_FAIL_OPEN_VERDICT` `{answerable: True, groundedness: 5, relevance: 5, reason: "critic_error_fail_open"}` — an infra hiccup in the *optional* critic must not block a legitimate answer.
- **Fail-opens are distinguishable.** It logs an `eval_error` line with `reason=critic_parse_or_infra_error (<type>)` + correlation id, so a fail-open pass is told apart from a genuine high-score pass. See [[wiki/llm/failure-modes]].
- **`max_tokens` deliberately NOT pinned low.** An earlier 120-token cap let verbose critics truncate their JSON, making every verdict an unparseable fail-open. Leaving it unpinned (fixed 2026-07-08) let the critic finish.
- **Why fail-open is safe here:** the layer-1 `KB_MIN_SCORE` floor already gated before generation, so the critic is a *second* opinion, not the only line of defense.

↩ Hub: [[wiki/concepts/abstain-and-critic]]
