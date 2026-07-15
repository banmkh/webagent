"""Stage 2 hardening: the forwarded bearer NEVER appears in logs or persistence.

"Never log the token" was discipline; this makes it a regression test. Drives a
full authenticated L1 action turn and an L2 confirm through the HTTP layer with
a sentinel api_token, capturing ALL loggers at DEBUG, then asserts the sentinel
appears nowhere in log output, in the persisted plan, or in the node-visible
host_context — while proving it DID reach the adapter (so the test can't pass
vacuously by the token never flowing at all).
"""

import json
import logging
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot.app import app
from copilot.auth import AuthContext

_SECRET = "SENTINEL-BEARER-a1b2c3-do-not-log"


def _authed(*_a, **_k):
    return AuthContext(authenticated=True, user_ref="u-1", roles=("gamer",))


def _classify_json(action_name: str, args: dict) -> str:
    return json.dumps(
        {"category": "action", "intent": "x", "action_name": action_name, "action_args": args}
    )


@pytest.fixture()
def _quiet_env(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "")
    monkeypatch.setenv("DEV_VERIFY_CODE", "000000")


def test_l1_action_never_logs_bearer(_quiet_env, caplog):
    caplog.set_level(logging.DEBUG)
    with patch("copilot.app.verify_user_token", _authed), \
         patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _classify_json("search_products", {"query": "x"})
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": []}
        with TestClient(app) as client:
            resp = client.post("/v1/chat", json={
                "message": "find x",
                "host_context": {"session_ref": "s1", "api_token": _SECRET},
            })
    assert resp.status_code == 200 and resp.json()["status"] == "executed"

    # The bearer DID flow to the adapter (non-vacuous)…
    assert mock_exec.await_args.kwargs.get("bearer") == _SECRET
    # …and to the LLM the token was invisible.
    assert _SECRET not in str(mock_llm.await_args_list)
    # Never in any log line, at any level.
    assert _SECRET not in caplog.text
    # Never echoed back to the client.
    assert _SECRET not in resp.text


def test_l2_confirm_never_logs_or_persists_bearer(_quiet_env, caplog):
    caplog.set_level(logging.DEBUG)
    with patch("copilot.app.verify_user_token", _authed), \
         patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _classify_json("update_profile", {"display_name": "Al"})
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": {"ok": True}}
        with TestClient(app) as client:
            first = client.post("/v1/chat", json={
                "message": "rename me to Al",
                "host_context": {"session_ref": "s1", "api_token": _SECRET},
            }).json()
            assert first["status"] == "needs_confirmation"
            plan_id = first["plan"]["plan_id"]

            # The PERSISTED plan must not contain the bearer (repr: the stored
            # dict holds a datetime, which json.dumps can't serialize).
            stored = await_plan(client, plan_id)
            assert stored and _SECRET not in repr(stored)

            confirmed = client.post(f"/v1/confirm/{plan_id}", json={
                "host_context": {"session_ref": "s1", "api_token": _SECRET},
            }).json()
    assert confirmed["status"] == "executed"
    assert mock_exec.await_args.kwargs.get("bearer") == _SECRET  # non-vacuous
    assert _SECRET not in caplog.text
    assert _SECRET not in json.dumps(confirmed)


def await_plan(client: TestClient, plan_id: str) -> dict:
    """Read the raw stored plan dict from the app's in-memory store."""
    store = client.app.state.store
    # InMemoryPlanStore keeps plans in a dict; reach in read-only for the assertion.
    plans = getattr(store, "_plans", {})
    return plans.get(plan_id, {})
