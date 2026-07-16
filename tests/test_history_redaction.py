"""F2 redaction: client-supplied conversation history reaches the LLM prompt (that's the point)
but NEVER leaks into logs, the response, or the persisted plan.

Modeled on test_no_bearer_logging.py. A PII-shaped sentinel rides in on ChatRequest.history; we
prove it DID reach the classify prompt (non-vacuous — history really is injected) yet appears in
no log line, no response body, and no stored plan.
"""

import json
import logging
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot.app import app
from copilot.auth import AuthContext

_PII = "SENTINEL-PII-ssn-000-00-1234-do-not-leak"
_HISTORY = [
    {"role": "user", "text": "look up my account"},
    {"role": "assistant", "text": f"your details: {_PII}"},
]


def _authed(*_a, **_k):
    return AuthContext(authenticated=True, user_ref="u-1", roles=("gamer",))


def _classify_json(category: str, action_name: str = "", args: dict | None = None) -> str:
    return json.dumps(
        {"category": category, "intent": "x", "action_name": action_name, "action_args": args or {}}
    )


@pytest.fixture()
def _quiet_env(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "")
    monkeypatch.setenv("DEV_VERIFY_CODE", "000000")


def test_history_reaches_prompt_but_is_never_logged(_quiet_env, caplog):
    caplog.set_level(logging.DEBUG)
    with patch("copilot.app.verify_user_token", _authed), \
         patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _classify_json("question")
        with TestClient(app) as client:
            resp = client.post("/v1/chat", json={
                "message": "what did you say about my account?",
                "host_context": {"session_ref": "s1"},
                "history": _HISTORY,
            })
    assert resp.status_code == 200
    # NON-VACUOUS: the history really was injected into the classify prompt…
    assert _PII in str(mock_llm.await_args_list)
    # …yet it appears in NO log line, at any level…
    assert _PII not in caplog.text
    # …and is never echoed back to the client.
    assert _PII not in resp.text


def test_history_never_enters_the_persisted_plan(_quiet_env, caplog):
    caplog.set_level(logging.DEBUG)
    with patch("copilot.app.verify_user_token", _authed), \
         patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        # An L2 action → a plan is built and persisted; history must not ride into it.
        mock_llm.return_value = _classify_json("action", "update_profile", {"display_name": "Al"})
        with TestClient(app) as client:
            first = client.post("/v1/chat", json={
                "message": "rename me",
                "host_context": {"session_ref": "s1"},
                "history": _HISTORY,
            }).json()
            assert first["status"] == "needs_confirmation"
            plan_id = first["plan"]["plan_id"]
            stored = client.app.state.store._plans.get(plan_id, {})
    # history was injected into the classify prompt (non-vacuous) but not into the stored plan.
    assert _PII in str(mock_llm.await_args_list)
    assert _PII not in repr(stored)
    assert _PII not in caplog.text
