"""Per-request LLM usage accounting (llm.start_usage / observability.log_llm_usage).

Counts only: the usage line never carries prompt text, labels or typed values.
"""

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions, llm
from copilot.site_profile import reset_profile, set_db_active_profile

from tests.test_ui_chat import AUTH, HC, el, llm_action, shop_snapshot


def _client(recorder, result):
    async def create(**kwargs):
        recorder.append(kwargs)
        return result
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _plain(content="ok", usage=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=usage)


def _stream(*texts, usage=None):
    async def gen():
        for t in texts:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=t))], usage=None)
        yield SimpleNamespace(choices=[], usage=usage)  # final usage-only chunk
    return gen()


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("COPILOT_LLM_BASE_URL", "COPILOT_LLM_THINKING", "COPILOT_LLM_STREAM", "COPILOT_LLM_STREAM_USAGE"):
        monkeypatch.delenv(k, raising=False)


@pytest.mark.asyncio
async def test_non_stream_usage_recorded():
    token = llm.start_usage()
    try:
        usage = SimpleNamespace(prompt_tokens=120, completion_tokens=30)
        with patch.object(llm, "_get_client", return_value=_client([], _plain(usage=usage))):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
            await llm.chat_completion([{"role": "user", "content": "hi"}])
        got = llm.current_usage()
    finally:
        llm.end_usage(token)
    assert (got.llm_calls, got.prompt_tokens, got.completion_tokens, got.usage_missing) == (2, 240, 60, 0)


@pytest.mark.asyncio
async def test_provider_cost_summed_per_request():
    """OpenRouter's usage block carries `cost` (USD); a call without it counts as cost_missing."""
    token = llm.start_usage()
    try:
        priced = _plain(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=10, cost=0.00012))
        unpriced = _plain(usage=SimpleNamespace(prompt_tokens=5, completion_tokens=1))
        with patch.object(llm, "_get_client", return_value=_client([], priced)):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
            await llm.chat_completion([{"role": "user", "content": "hi"}])
        with patch.object(llm, "_get_client", return_value=_client([], unpriced)):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
        got = llm.current_usage()
    finally:
        llm.end_usage(token)
    assert got.cost_usd == pytest.approx(0.00024)
    assert got.cost_missing == 1


@pytest.mark.asyncio
async def test_local_backend_never_requests_usage_accounting(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("COPILOT_LLM_STREAM", "off")
    calls = []
    with patch.object(llm, "_get_client", return_value=_client(calls, _plain(usage=None))):
        await llm.chat_completion([{"role": "user", "content": "hi"}])
    assert "usage" not in calls[0].get("extra_body", {})


@pytest.mark.asyncio
async def test_stream_usage_chunk_recorded_and_stream_options_sent(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://llm.local/v1")
    calls = []
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=4)
    token = llm.start_usage()
    try:
        with patch.object(llm, "_get_client", return_value=_client(calls, _stream("a", "b", usage=usage))):
            out = await llm.chat_completion([{"role": "user", "content": "hi"}])
        got = llm.current_usage()
    finally:
        llm.end_usage(token)
    assert out == "ab"
    assert calls[0]["stream"] is True and calls[0]["stream_options"] == {"include_usage": True}
    assert (got.llm_calls, got.prompt_tokens, got.completion_tokens) == (1, 10, 4)


@pytest.mark.asyncio
async def test_stream_usage_off_no_stream_options(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("COPILOT_LLM_STREAM_USAGE", "off")
    calls = []
    token = llm.start_usage()
    try:
        with patch.object(llm, "_get_client", return_value=_client(calls, _stream("a"))):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
        got = llm.current_usage()
    finally:
        llm.end_usage(token)
    assert "stream_options" not in calls[0]
    assert (got.llm_calls, got.usage_missing) == (1, 1)


@pytest.mark.asyncio
async def test_missing_usage_counts_usage_missing():
    token = llm.start_usage()
    try:
        with patch.object(llm, "_get_client", return_value=_client([], _plain(usage=None))):
            await llm.chat_completion([{"role": "user", "content": "hi"}])
        got = llm.current_usage()
    finally:
        llm.end_usage(token)
    assert (got.llm_calls, got.prompt_tokens, got.completion_tokens, got.usage_missing) == (1, 0, 0, 1)


@pytest.mark.asyncio
async def test_return_type_still_str_and_no_accumulator_is_fine():
    assert llm.current_usage() is None
    with patch.object(llm, "_get_client", return_value=_client([], _plain("hello"))):
        out = await llm.chat_completion([{"role": "user", "content": "hi"}])
    assert out == "hello" and isinstance(out, str)


# ── Wired into /v1/chat ───────────────────────────────────────────────────────


@pytest.fixture()
def chat_env(monkeypatch):
    monkeypatch.setenv("COPILOT_UI_AGENT_ENABLED", "true")
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "svc-token")
    monkeypatch.delenv("COPILOT_USAGE_LOG", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    actions.reset_catalog()
    set_db_active_profile(None)
    reset_profile()
    yield
    actions.reset_catalog()
    set_db_active_profile(None)
    reset_profile()


async def _fake_completion(messages, **kwargs):
    llm._count_call()
    llm._record(SimpleNamespace(prompt_tokens=100, completion_tokens=20))
    return llm_action("ui_fill", {"fields": [{"target": "e6", "value": "SECRET-VALUE-42"}]})


def _post(client, snapshot):
    body = {"message": "my name is SECRET-VALUE-42", "host_context": HC}
    if snapshot:
        body["dom_snapshot"] = snapshot
    return client.post("/v1/chat", json=body, headers=AUTH)


def test_chat_logs_one_usage_line_counts_only(chat_env, caplog):
    from copilot.app import app

    snap = shop_snapshot()
    snap["elements"][5]["label"] = "LABEL-LEAK-99"
    with patch("copilot.nodes.classify.llm.chat_completion", new=_fake_completion), TestClient(app) as client:
        with caplog.at_level(logging.INFO, logger="copilot.usage"):
            resp = _post(client, snap)
    assert resp.json()["status"] == "execute"
    lines = [r for r in caplog.records if r.name == "copilot.usage"]
    assert len(lines) == 1
    record = json.loads(lines[0].getMessage())
    assert set(record) == {
        "event", "correlation_id", "llm_calls", "prompt_tokens", "completion_tokens",
        "usage_missing", "cost_usd", "cost_missing", "mode", "ui_step", "guide", "status", "tool",
    }
    assert record["event"] == "llm_usage" and record["mode"] == "ui" and record["ui_step"] == 1
    assert (record["llm_calls"], record["prompt_tokens"], record["completion_tokens"]) == (1, 100, 20)
    assert record["status"] == "execute" and record["tool"] == "ui_fill" and record["guide"] is False
    raw = lines[0].getMessage()
    for secret in ("SECRET-VALUE-42", "LABEL-LEAK-99", "my name is"):
        assert secret not in raw


def test_usage_logged_for_api_mode_too(chat_env, caplog):
    from copilot.app import app

    with patch("copilot.nodes.classify.llm.chat_completion", new=_fake_completion), TestClient(app) as client:
        with caplog.at_level(logging.INFO, logger="copilot.usage"):
            _post(client, None)
    record = json.loads(next(r for r in caplog.records if r.name == "copilot.usage").getMessage())
    assert record["mode"] == "api" and record["ui_step"] == 0


def test_usage_log_file_appended(chat_env, monkeypatch, tmp_path):
    from copilot.app import app

    path = tmp_path / "usage.jsonl"
    monkeypatch.setenv("COPILOT_USAGE_LOG", str(path))
    with patch("copilot.nodes.classify.llm.chat_completion", new=_fake_completion), TestClient(app) as client:
        _post(client, shop_snapshot())
        _post(client, None)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r["mode"] for r in rows] == ["ui", "api"]
    assert all(r["event"] == "llm_usage" for r in rows)


def test_usage_logging_failure_never_fails_a_chat(chat_env, monkeypatch):
    from copilot.app import app

    monkeypatch.setenv("COPILOT_USAGE_LOG", "/nonexistent-dir/usage.jsonl")
    with patch("copilot.nodes.classify.llm.chat_completion", new=_fake_completion), TestClient(app) as client:
        assert _post(client, shop_snapshot()).status_code == 200


@pytest.mark.asyncio
async def test_retry_counts_every_attempt(monkeypatch):
    monkeypatch.setattr(llm, "_BACKOFF_SECONDS", 0)
    results = [llm.MalformedCompletionError("no choices"), _plain("ok", SimpleNamespace(prompt_tokens=5, completion_tokens=1))]

    async def create(**kwargs):
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    token = llm.start_usage()
    try:
        with patch.object(llm, "_get_client", return_value=client):
            assert await llm.chat_completion([{"role": "user", "content": "hi"}]) == "ok"
        got = llm.current_usage()
    finally:
        llm.end_usage(token)
    assert (got.llm_calls, got.prompt_tokens, got.usage_missing) == (2, 5, 0)
