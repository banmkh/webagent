"""chat_completion retry policy: transient faults retried, deterministic raised.

Live finding (2026-07-08 steam-clone integration test): free-model provider
routes intermittently return 429s and malformed bodies (choices=None),
degrading ~1 in 5 turns to the outlier/abstain fallbacks. One short-backoff
retry absorbs almost all of them; 402 (credit ceiling) must NOT be retried —
it is deterministic and retrying would triple the latency of every failure.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from copilot import llm


class _FakeStatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"status {status_code}")
        self.status_code = status_code


def _completion(text: str):
    message = SimpleNamespace(content=text)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _client_returning(*results):
    """Fake AsyncOpenAI whose create() pops one result (exception → raised) per call."""
    queue = list(results)

    async def create(**kwargs):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    completions = SimpleNamespace(create=create)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


@pytest.mark.asyncio
async def test_retries_429_then_succeeds(monkeypatch):
    monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())
    client = _client_returning(_FakeStatusError(429), _completion("ok"))
    with patch.object(llm, "_get_client", return_value=client):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"


@pytest.mark.asyncio
async def test_retries_malformed_choices_then_succeeds(monkeypatch):
    monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())
    malformed = SimpleNamespace(choices=None)
    client = _client_returning(malformed, _completion("ok"))
    with patch.object(llm, "_get_client", return_value=client):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"


@pytest.mark.asyncio
async def test_402_raises_immediately_no_retry(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr(llm.asyncio, "sleep", sleep)
    client = _client_returning(_FakeStatusError(402), _completion("never reached"))
    with patch.object(llm, "_get_client", return_value=client):
        with pytest.raises(_FakeStatusError):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_exhausted_retries_raise_last_error(monkeypatch):
    monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())
    client = _client_returning(
        _FakeStatusError(429), _FakeStatusError(503), _FakeStatusError(429)
    )
    with patch.object(llm, "_get_client", return_value=client):
        with pytest.raises(_FakeStatusError):
            await llm.chat_completion([{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_success_path_unchanged(monkeypatch):
    client = _client_returning(_completion("answer"))
    with patch.object(llm, "_get_client", return_value=client):
        assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "answer"
