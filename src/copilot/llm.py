"""LLM client: openai SDK at OpenRouter base_url.

NEVER log the messages array or the API key.
Temperature 0 for classify / plan calls.
"""

import os

import openai


def _get_client() -> openai.AsyncOpenAI:
    api_key = os.environ.get("OPENROUTER_API_KEY", "")
    return openai.AsyncOpenAI(
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
    )


def _get_model() -> str:
    return os.environ.get("COPILOT_MODEL", "openai/gpt-4o-mini")


def _get_max_tokens() -> int:
    """Per-request output cap. Configurable so unfunded/free-tier OpenRouter keys
    (which reject requests whose max_tokens exceeds the affordable ceiling) still work.
    """
    try:
        return int(os.environ.get("COPILOT_MAX_TOKENS", "768"))
    except ValueError:
        return 768


async def chat_completion(
    messages: list[dict[str, str]],
    temperature: float = 0.0,
    max_tokens: int | None = None,
    model: str | None = None,
) -> str:
    """Call OpenRouter chat completion. Returns the content string.

    NEVER log messages or the API key.
    """
    client = _get_client()
    resolved_model = model if model is not None else _get_model()
    resolved_max_tokens = max_tokens if max_tokens is not None else _get_max_tokens()
    response = await client.chat.completions.create(
        model=resolved_model,
        messages=messages,
        temperature=temperature,
        max_tokens=resolved_max_tokens,
    )
    return response.choices[0].message.content or ""
