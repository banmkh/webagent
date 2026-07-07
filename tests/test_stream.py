"""SSE streaming endpoint (POST /v1/chat/stream) — contract streaming-v1 server side.

All offline: the LLM is mocked (classify + generate routed by prompt), the KB uses
the deterministic FakeEmbedder index, and the plan store is in-memory. TestClient
buffers the whole event-stream into resp.text, which we parse back into events.
"""

import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

# Reference copilot.app.app FRESHLY (not `from copilot.app import app`): test_cors
# reloads the module, and a stale module-level app binding would carry exception
# handlers wired to a superseded _AuthError class. See tests/test_cors.py.
import copilot.app
from copilot.store import InMemoryPlanStore

_HOST_CTX = {"session_ref": "sess-test", "user_ref": "user-test", "page_url": ""}


def _app():
    return copilot.app.app


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    """Parse an SSE body into an ordered list of (event, json-decoded data)."""
    events: list[tuple[str, dict]] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        event = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data = line[len("data:"):].strip()
        events.append((event, json.loads(data) if data else {}))
    return events


def _llm_router(classify_resp: str, generate_resp: str = ""):
    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return classify_resp
        return generate_resp

    return _side_effect


_QUESTION_CLASSIFY = json.dumps(
    {"category": "question", "intent": "return policy", "action_name": "", "action_args": {}}
)


def _stream(client: TestClient, message: str, headers: dict | None = None):
    body = {"message": message, "host_context": _HOST_CTX}
    resp = client.post("/v1/chat/stream", json=body, headers=headers or {})
    return resp


# ── Token chunking helper ──────────────────────────────────────────────────────


def test_token_pieces_reconstruct_verbatim():
    for text in ["", "hello", "hello world", "  leading ws kept", "多字节 text 混合",
                 "a\nb\n\nc", "trailing space "]:
        pieces = copilot.app._token_pieces(text)
        assert "".join(pieces) == text          # deltas re-concatenate to the exact input


# ── Question path: token deltas then a terminal result ─────────────────────────


def test_stream_question_emits_tokens_then_result(kb_index, monkeypatch):
    monkeypatch.setattr("copilot.app.init_knowledge_index", lambda cfg, embedder=None: None)
    answer = "You can return items within 30 days for a full refund."

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _llm_router(_QUESTION_CLASSIFY, answer)
        with TestClient(_app()) as client:
            client.app.state.store = InMemoryPlanStore()
            resp = _stream(client, "return items refund")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(resp.text)

    names = [e for e, _ in events]
    assert names[-1] == "result"                       # result is terminal + last
    assert names.count("result") == 1                  # exactly one
    assert "token" in names                            # L1 question path streams tokens
    assert all(n == "token" for n in names[:-1])       # only tokens precede it

    streamed = "".join(d["text"] for e, d in events if e == "token")
    result = next(d for e, d in events if e == "result")
    assert result["status"] == "answered"
    assert streamed == result["answer"]                # deltas reconstruct the answer exactly
    assert "30 days" in result["answer"]
    assert result["citations"][0]["source"] == "returns.md"


def test_stream_result_matches_plain_chat(kb_index, monkeypatch):
    """The `result` event is byte-for-byte the shape POST /v1/chat returns."""
    monkeypatch.setattr("copilot.app.init_knowledge_index", lambda cfg, embedder=None: None)
    answer = "You can return items within 30 days for a full refund."

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _llm_router(_QUESTION_CLASSIFY, answer)
        with TestClient(_app()) as client:
            client.app.state.store = InMemoryPlanStore()
            plain = client.post(
                "/v1/chat", json={"message": "return items refund", "host_context": _HOST_CTX}
            ).json()
            stream_resp = _stream(client, "return items refund")

    result = next(d for e, d in _parse_sse(stream_resp.text) if e == "result")
    assert result == plain


# ── Action path: no token stream, plan carried on the result ───────────────────


def test_stream_action_emits_only_result_with_plan_id(monkeypatch):
    classify = json.dumps(
        {"category": "action", "intent": "update", "action_name": "update_profile",
         "action_args": {"display_name": "Alice"}}
    )
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = classify
        with TestClient(_app()) as client:
            client.app.state.store = InMemoryPlanStore()
            resp = _stream(client, "update my display name to Alice")

    events = _parse_sse(resp.text)
    names = [e for e, _ in events]
    assert names == ["result"]                         # confirm cards are not streamable text
    result = events[0][1]
    assert result["status"] == "needs_confirmation"
    assert result["plan"]["plan_id"]                   # L2 plan persisted, id stamped


# ── Auth + error framing ───────────────────────────────────────────────────────


def test_stream_401_without_token(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "secret-token")
    with TestClient(_app()) as client:
        client.app.state.store = InMemoryPlanStore()
        resp = _stream(client, "hello")
    # Auth runs before the stream opens: a plain JSON 401, not an event-stream.
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "missing_token"
    assert "correlation_id" in body


def test_stream_error_event_on_midstream_failure(monkeypatch):
    async def _boom(state):
        raise RuntimeError("graph exploded")

    with patch("copilot.app.run_chat", new=_boom):
        with TestClient(_app()) as client:
            client.app.state.store = InMemoryPlanStore()
            resp = _stream(client, "anything", headers={"X-Correlation-ID": "cid-9"})

    assert resp.status_code == 200                      # stream opened, error is in-band
    events = _parse_sse(resp.text)
    assert [e for e, _ in events] == ["error"]          # terminal error replaces result
    _, data = events[0]
    assert data["error"]["code"] == "internal_error"
    assert data["correlation_id"] == "cid-9"


def test_stream_uses_same_auth_as_chat(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "secret-token")
    classify = json.dumps(
        {"category": "action", "intent": "u", "action_name": "update_profile",
         "action_args": {"display_name": "A"}}
    )
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = classify
        with TestClient(_app()) as client:
            client.app.state.store = InMemoryPlanStore()
            resp = _stream(client, "update name", headers={"Authorization": "Bearer secret-token"})
    assert resp.status_code == 200
    assert [e for e, _ in _parse_sse(resp.text)] == ["result"]
