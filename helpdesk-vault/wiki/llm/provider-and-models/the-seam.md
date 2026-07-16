---
type: llm
tags: [openrouter, openai-sdk]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# The OpenRouter Seam

`chat_completion(messages, temperature=0.0, max_tokens=None, model=None)`
(`src/copilot/llm.py:56`) is the single entry every node uses. `_get_client`
(`llm.py:25`) builds
`openai.AsyncOpenAI(api_key=OPENROUTER_API_KEY, base_url="https://openrouter.ai/api/v1")`.

Using the OpenAI SDK against OpenRouter means the app speaks a standard
chat-completions API while OpenRouter brokers to whatever underlying provider
serves the chosen model — a clean provider seam with **one call site** to change.
That single-call-site design is what keeps future changes (e.g. per-role
`base_url`) small.

Part of [[wiki/llm/provider-and-models]].
