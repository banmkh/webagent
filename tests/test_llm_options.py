"""LLM client options for a local backend: thinking off + streaming (load test 2026-08-27).

- On a local backend (COPILOT_LLM_BASE_URL set) the client asks the chat template to skip
  the thinking phase and streams the completion; both are env-overridable.
- On OpenRouter (no base URL) no stream and no thinking switch; the only extra is usage
  accounting (`usage.include`), so each call reports its real cost.
- A stream with no chunks is a retryable malformed completion.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from copilot import llm


def _chunks(*texts, reasoning=None):
    async def gen():
        if reasoning:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None, reasoning_content=reasoning))])
        for t in texts:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=t))])
        yield SimpleNamespace(choices=[])  # usage-only trailer
    return gen()


def _client(recorder, result):
    async def create(**kwargs):
        recorder.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return result
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


@pytest.mark.asyncio
async def test_local_backend_defaults_to_no_thinking_and_streaming(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.delenv("COPILOT_LLM_THINKING", raising=False)
    monkeypatch.delenv("COPILOT_LLM_STREAM", raising=False)
    calls = []
    with patch.object(llm, "_get_client", return_value=_client(calls, _chunks("{\"a\":", " 1}", reasoning="hmm"))):
        out = await llm.chat_completion([{"role": "user", "content": "hi"}])
    assert out == '{"a": 1}'  # reasoning deltas ignored, content concatenated
    assert calls[0]["stream"] is True
    assert calls[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


@pytest.mark.asyncio
async def test_openrouter_default_sends_only_usage_accounting(monkeypatch):
    monkeypatch.delenv("COPILOT_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("COPILOT_LLM_THINKING", raising=False)
    monkeypatch.delenv("COPILOT_LLM_STREAM", raising=False)
    calls = []
    plain = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    with patch.object(llm, "_get_client", return_value=_client(calls, plain)):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"
    assert "stream" not in calls[0]
    assert calls[0]["extra_body"] == {"usage": {"include": True}}


@pytest.mark.asyncio
async def test_env_overrides(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("COPILOT_LLM_THINKING", "on")
    monkeypatch.setenv("COPILOT_LLM_STREAM", "off")
    calls = []
    plain = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    with patch.object(llm, "_get_client", return_value=_client(calls, plain)):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"
    assert "stream" not in calls[0]
    assert calls[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": True}}


@pytest.mark.asyncio
async def test_empty_stream_is_retried_then_fails(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.delenv("COPILOT_LLM_STREAM", raising=False)
    monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())
    calls = []

    async def empty():
        if False:
            yield None

    async def create(**kwargs):
        calls.append(kwargs)
        return empty()

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with patch.object(llm, "_get_client", return_value=client):
        with pytest.raises(llm.MalformedCompletionError):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
    assert len(calls) == llm._MAX_ATTEMPTS


@pytest.mark.asyncio
async def test_openrouter_explicit_thinking_off_uses_reasoning_param(monkeypatch):
    monkeypatch.delenv("COPILOT_LLM_BASE_URL", raising=False)
    monkeypatch.setenv("COPILOT_LLM_THINKING", "off")
    monkeypatch.delenv("COPILOT_LLM_STREAM", raising=False)
    calls = []
    plain = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    with patch.object(llm, "_get_client", return_value=_client(calls, plain)):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"
    assert calls[0]["extra_body"] == {"reasoning": {"enabled": False}, "usage": {"include": True}}
    assert "stream" not in calls[0]



@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://openrouter.ai/api/v1", "https://OpenRouter.ai/api/v1/"])
async def test_explicit_openrouter_base_url_is_not_a_local_backend(monkeypatch, url):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", url)
    monkeypatch.setenv("COPILOT_LLM_THINKING", "off")
    monkeypatch.delenv("COPILOT_LLM_STREAM", raising=False)
    calls = []
    plain = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    with patch.object(llm, "_get_client", return_value=_client(calls, plain)):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"
    assert "stream" not in calls[0]
    assert calls[0]["extra_body"]["reasoning"] == {"enabled": False}
    assert "chat_template_kwargs" not in calls[0]["extra_body"]
