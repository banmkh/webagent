---
type: llm
tags: [model-routing, critic]
updated: 2026-07-16
status: current
sources: ["src/copilot/config.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py"]
---

# Per-Role Model Routing

The three LLM roles are routed independently so the critic can run on a
**different model family** than the answerer, decorrelating their errors (a model
rarely rubber-stamps a peer model's mistake the way it would its own):

| Role | Env var | Fallback | Read at |
|------|---------|----------|---------|
| Answerer (generate) | `COPILOT_MODEL` | `openai/gpt-4o-mini` | `config.py:57` |
| Classifier | `CLASSIFY_MODEL` | empty → `COPILOT_MODEL` | `config.py:58` |
| Critic (evaluate) | `EVAL_MODEL` | empty → `COPILOT_MODEL` | `config.py:70` |

`classify_node` passes `model=cfg.classify_model or cfg.model`
(`nodes/classify.py:70`); `evaluate_node` passes `model=cfg.eval_model or None`,
and a `None` model makes `chat_completion` fall back to `_get_model()` =
`COPILOT_MODEL` (`nodes/evaluate.py:71`). An empty override always resolves to
the answerer model.

Part of [[wiki/llm/provider-and-models]].
