"""LLM client: openai SDK at OpenRouter base_url.

NEVER log the messages array or the API key.
Temperature 0 for classify / plan calls.
"""

import asyncio
import os

import openai

# Transient upstream faults worth one short-backoff retry. Free-model provider
# routes intermittently return 429s, 5xx, or malformed bodies (choices=None);
# observed live 2026-07-08 degrading roughly 1 in 5 turns. Deterministic
# failures (402 credit ceiling, 401 auth) are NOT retried.
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504, 524}
_MAX_ATTEMPTS = 3  # 1 call + 2 retries
_BACKOFF_SECONDS = 0.5  # multiplied by attempt number


class MalformedCompletionError(RuntimeError):
    """Upstream returned a completion without choices (flaky provider route)."""


_DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


def _get_client() -> openai.AsyncOpenAI:
    """OpenAI-compatible client for the configured LLM backend.

    COPILOT_LLM_BASE_URL overrides the provider (empty → OpenRouter). This is the
    seam that lets local dev point at an alternative OpenAI-compatible backend
    (e.g. scripts/claude_llm_shim.py) without code changes. The key falls back to
    a placeholder for backends that don't check auth (a real provider would 401
    loudly, so a missing key still surfaces).
    """
    api_key = os.environ.get("OPENROUTER_API_KEY") or "local-dev-unused"
    base_url = os.environ.get("COPILOT_LLM_BASE_URL") or _DEFAULT_BASE_URL
    return openai.AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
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


def _local_backend() -> bool:
    """True when COPILOT_LLM_BASE_URL points at our own OpenAI-compatible server
    (llama.cpp / vLLM / shim) rather than OpenRouter."""
    return bool(os.environ.get("COPILOT_LLM_BASE_URL"))


def thinking_enabled() -> bool | None:
    """Whether to ask the backend to run its "thinking" phase.

    COPILOT_LLM_THINKING = on | off | auto (default). auto → OFF on a local backend
    (gemma-4 spent 300–1,000 hidden reasoning tokens per classify call — 26 s → 9 s
    without it, load test 2026-08-27) and untouched (None → no parameter sent) on
    OpenRouter. An explicit on/off on OpenRouter is sent as its unified
    `reasoning: {"enabled": …}` parameter (GLM/DeepSeek/Qwen reason by default).
    """
    v = os.environ.get("COPILOT_LLM_THINKING", "auto").strip().lower()
    if v in ("on", "true", "1"):
        return True
    if v in ("off", "false", "0"):
        return False
    return False if _local_backend() else None


def stream_enabled() -> bool:
    """Stream tokens from the backend and assemble them (same return value).

    COPILOT_LLM_STREAM = on | off | auto (default). auto → ON for a local backend:
    a Cloudflare tunnel cuts any response that sends no bytes for ~100 s (HTTP 524),
    which is exactly a long non-streamed generation queued behind busy slots.
    Streaming sends the first bytes within ~1 s, so the connection stays alive.
    """
    v = os.environ.get("COPILOT_LLM_STREAM", "auto").strip().lower()
    if v in ("on", "true", "1"):
        return True
    if v in ("off", "false", "0"):
        return False
    return _local_backend()


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, MalformedCompletionError):
        return True
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
        return True
    # Covers RateLimitError (429) and transient 5xx; excludes 402/401/4xx logic errors.
    return getattr(exc, "status_code", None) in _RETRYABLE_STATUS


async def chat_completion(
    messages: list[dict[str, str]],
    temperature: float = 0.0,
    max_tokens: int | None = None,
    model: str | None = None,
) -> str:
    """Call OpenRouter chat completion. Returns the content string.

    Retries transient faults (429/5xx/connection/malformed body) up to
    _MAX_ATTEMPTS with short linear backoff; deterministic errors raise
    immediately. NEVER log messages or the API key.
    """
    client = _get_client()
    resolved_model = model if model is not None else _get_model()
    resolved_max_tokens = max_tokens if max_tokens is not None else _get_max_tokens()
    kwargs: dict = {}
    thinking = thinking_enabled()
    if thinking is not None:
        if _local_backend():
            # llama.cpp / vLLM honour the chat template's thinking switch via this kwarg.
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": thinking}}
        else:
            # OpenRouter's unified reasoning control (GLM / DeepSeek / Qwen reason by default).
            kwargs["extra_body"] = {"reasoning": {"enabled": thinking}}
    stream = stream_enabled()
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            if stream:
                response = await client.chat.completions.create(
                    model=resolved_model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=resolved_max_tokens,
                    stream=True,
                    **kwargs,
                )
                return await _collect_stream(response)
            response = await client.chat.completions.create(
                model=resolved_model,
                messages=messages,
                temperature=temperature,
                max_tokens=resolved_max_tokens,
                **kwargs,
            )
            if not getattr(response, "choices", None):
                raise MalformedCompletionError("completion has no choices")
            return response.choices[0].message.content or ""
        except Exception as exc:
            if attempt == _MAX_ATTEMPTS or not _is_retryable(exc):
                raise
            await asyncio.sleep(_BACKOFF_SECONDS * attempt)
    raise AssertionError("unreachable")  # loop always returns or raises


async def _collect_stream(response) -> str:
    """Assemble the visible content from a streamed completion.

    Reasoning deltas (``delta.reasoning_content``) are ignored — callers only ever
    consumed the visible content. A stream that yields no chunks at all is treated
    like a body without choices (retryable MalformedCompletionError).
    """
    parts: list[str] = []
    saw_chunk = False
    async for chunk in response:
        saw_chunk = True
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        text = getattr(delta, "content", None) if delta is not None else None
        if text:
            parts.append(text)
    if not saw_chunk:
        raise MalformedCompletionError("stream yielded no chunks")
    return "".join(parts)

