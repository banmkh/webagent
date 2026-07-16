"""app forwards the host-native api_token as the execution bearer.

The aud=copilot JWT (auth_token) authenticates the user TO the co-pilot, but the
host's own API rejects it. The real host session token (api_token) is what gets
forwarded on action calls — preferred over auth_token, and only for a VERIFIED
caller. Verified by capturing the state handed to run_chat.
"""

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from copilot.app import app
from copilot.auth import GUEST, AuthContext
from copilot.result import STATUS_ANSWERED, AgentResult


def _authed(*_a, **_k):
    return AuthContext(authenticated=True, user_ref="u-1", roles=("gamer",))


def _guest(*_a, **_k):
    return GUEST


def _capture_bearer(store: dict):
    async def fake_run_chat(state):
        store["auth_bearer"] = state.get("auth_bearer")
        return AgentResult(status=STATUS_ANSWERED, answer="ok"), {}
    return AsyncMock(side_effect=fake_run_chat)


def _post(client, host_context):
    return client.post("/v1/chat", json={"message": "hi", "host_context": host_context})


def test_api_token_preferred_as_bearer(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "")
    cap: dict = {}
    with patch("copilot.app.verify_user_token", _authed), \
         patch("copilot.app.run_chat", new=_capture_bearer(cap)):
        resp = _post(TestClient(app), {
            "session_ref": "s1", "auth_token": "copilot-jwt", "api_token": "real-session-tok",
        })
    assert resp.status_code == 200
    assert cap["auth_bearer"] == "real-session-tok"  # api_token wins over auth_token


def test_falls_back_to_auth_token_when_no_api_token(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "")
    cap: dict = {}
    with patch("copilot.app.verify_user_token", _authed), \
         patch("copilot.app.run_chat", new=_capture_bearer(cap)):
        resp = _post(TestClient(app), {"session_ref": "s1", "auth_token": "copilot-jwt"})
    assert resp.status_code == 200
    assert cap["auth_bearer"] == "copilot-jwt"


def test_no_bearer_for_guest(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "")
    cap: dict = {}
    with patch("copilot.app.verify_user_token", _guest), \
         patch("copilot.app.run_chat", new=_capture_bearer(cap)):
        resp = _post(TestClient(app), {"session_ref": "s1", "api_token": "real-session-tok"})
    assert resp.status_code == 200
    assert cap["auth_bearer"] == ""  # unverified caller → never forward a token
