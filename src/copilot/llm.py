"""LLM client: openai SDK at OpenRouter base_url.

NEVER log the messages array or the API key — except through `copilot.trace` at the
operator-chosen COPILOT_TRACE=full experiment level (secrets masked there).
Temperature 0 for classify / plan calls.
"""

import asyncio
import os
from urllib.parse import urlsplit
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass

import openai

from copilot import trace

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


@dataclass
class LlmUsage:
    """Per-request LLM accounting (counts only — never prompt text). The accumulator is a
    MUTABLE object held in a ContextVar: nodes mutate it rather than re-`set`, so LangGraph
    child tasks (which run in a copied context holding the same reference) all add to it."""

    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    usage_missing: int = 0   # calls whose response carried no usage block
    cost_usd: float = 0.0    # provider-reported spend (OpenRouter `usage.cost`), summed over calls
    cost_missing: int = 0    # calls whose usage block carried no cost (local backends, other providers)


_USAGE: ContextVar[LlmUsage | None] = ContextVar("llm_usage", default=None)
_LAST_CALL_USAGE: ContextVar[object] = ContextVar("llm_last_call_usage", default=None)


def start_usage() -> Token:
    return _USAGE.set(LlmUsage())


def current_usage() -> LlmUsage | None:
    return _USAGE.get()


def end_usage(token: Token) -> None:
    _USAGE.reset(token)


def _record(usage: object) -> None:
    _LAST_CALL_USAGE.set(usage)
    acc = _USAGE.get()
    if acc is None:
        return
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    if isinstance(prompt, int) or isinstance(completion, int):
        acc.prompt_tokens += prompt if isinstance(prompt, int) else 0
        acc.completion_tokens += completion if isinstance(completion, int) else 0
    else:
        acc.usage_missing += 1
    cost = getattr(usage, "cost", None)
    if isinstance(cost, (int, float)) and not isinstance(cost, bool):
        acc.cost_usd += float(cost)
    else:
        acc.cost_missing += 1


def _count_call() -> None:
    acc = _USAGE.get()
    if acc is not None:
        acc.llm_calls += 1


def _stream_usage_enabled() -> bool:
    """COPILOT_LLM_STREAM_USAGE=off → never send stream_options (kill switch for backends that
    reject it; usage then degrades to usage_missing)."""
    return os.environ.get("COPILOT_LLM_STREAM_USAGE", "on").strip().lower() not in ("off", "false", "0")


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
    (llama.cpp / vLLM / shim) rather than OpenRouter. An explicit OpenRouter base URL is still
    OpenRouter: treating it as local sent the llama.cpp thinking switch, which OpenRouter ignores,
    so DeepSeek reasoned through the whole token cap and returned an empty completion."""
    url = os.environ.get("COPILOT_LLM_BASE_URL", "").strip()
    if not url:
        return False
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return True
    return not (host == "openrouter.ai" or host.endswith(".openrouter.ai"))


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
    if not _local_backend():
        # OpenRouter usage accounting: the usage block then carries the call's real `cost` (USD).
        kwargs["extra_body"] = {**kwargs.get("extra_body", {}), "usage": {"include": True}}
    stream = stream_enabled()
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        _count_call()  # every attempt, retries included, is a billable call
        t0 = time.monotonic()
        _LAST_CALL_USAGE.set(None)
        try:
            if stream:
                response = await client.chat.completions.create(
                    model=resolved_model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=resolved_max_tokens,
                    stream=True,
                    **({"stream_options": {"include_usage": True}} if _stream_usage_enabled() else {}),
                    **kwargs,
                )
                text = await _collect_stream(response)
            else:
                response = await client.chat.completions.create(
                    model=resolved_model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=resolved_max_tokens,
                    **kwargs,
                )
                if not getattr(response, "choices", None):
                    raise MalformedCompletionError("completion has no choices")
                _record(getattr(response, "usage", None))
                text = response.choices[0].message.content or ""
            _trace_call(resolved_model, temperature, resolved_max_tokens, attempt, t0, messages, text, None)
            return text
        except Exception as exc:
            _trace_call(resolved_model, temperature, resolved_max_tokens, attempt, t0, messages, None, exc)
            if attempt == _MAX_ATTEMPTS or not _is_retryable(exc):
                raise
            await asyncio.sleep(_BACKOFF_SECONDS * attempt)
    raise AssertionError("unreachable")  # loop always returns or raises


def _trace_call(model: str, temperature: float, max_tokens: int, attempt: int, t0: float,
                messages: list[dict[str, str]], text: str | None, exc: Exception | None) -> None:
    """One `llm.call` trace event per attempt (no-op unless COPILOT_TRACE is set)."""
    if not trace.enabled():
        return
    usage = _LAST_CALL_USAGE.get()
    meta = {
        "model": model, "temperature": temperature, "max_tokens": max_tokens, "attempt": attempt,
        "latency_ms": round((time.monotonic() - t0) * 1000), "ok": exc is None,
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "cost_usd": getattr(usage, "cost", None),
        "n_messages": len(messages),
        "completion_chars": len(text) if text is not None else None,
        "empty_completion": text == "" if text is not None else None,
    }
    if exc is not None:
        meta["error"] = type(exc).__name__
        meta["status_code"] = getattr(exc, "status_code", None)
    trace.event("llm.call", meta=meta, full={"messages": messages, "completion": text})


async def _collect_stream(response) -> str:
    """Assemble the visible content from a streamed completion.

    Reasoning deltas (``delta.reasoning_content``) are ignored — callers only ever
    consumed the visible content. A stream that yields no chunks at all is treated
    like a body without choices (retryable MalformedCompletionError).
    """
    parts: list[str] = []
    saw_chunk = False
    usage = None
    async for chunk in response:
        saw_chunk = True
        usage = getattr(chunk, "usage", None) or usage  # the final chunk carries it (empty choices)
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        text = getattr(delta, "content", None) if delta is not None else None
        if text:
            parts.append(text)
    if not saw_chunk:
        raise MalformedCompletionError("stream yielded no chunks")
    _record(usage)
    return "".join(parts)

