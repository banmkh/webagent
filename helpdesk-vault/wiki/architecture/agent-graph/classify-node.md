---
type: architecture
tags: [langgraph, classify, routing, llm-resilience]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py"]
---

# classify node

**classify** (`classify_node`, `src/copilot/nodes/classify.py`) is the single LLM call that
routes the turn. It asks the model for JSON `{category, intent, action_name, action_args}` and
picks one of three categories: `action` (maps to exactly one registered action), `question`
(answerable from the KB), or `outlier` (neither). Its system prompt forbids ever emitting an
`*_id` field or any `sensitivity`/`risk` field — see [[wiki/security/sensitivity-model]]. On any
exception it logs the exception **type only** and falls back to `outlier` (a silent swallow here
once hid a hard 402 from the LLM provider).

Two credit-resilience refinements (see [[wiki/llm/failure-modes]]): a **bare greeting
short-circuits before the call**, returning a canned reply as an *answered* turn with **zero
tokens**; and the call carries its **own small output cap** (`COPILOT_CLASSIFY_MAX_TOKENS`,
default 64), so classification survives a lower affordability ceiling than a full answer.

← Back to [[wiki/architecture/agent-graph]]
