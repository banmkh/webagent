"""host_delegated execution mode (ADR-0005 Option A — plan-only planner).

With COPILOT_EXECUTION_MODE=host_delegated the copilot NEVER dispatches HTTP to
the host. Instead:
- L1 chat returns {"status":"execute","tool_name","args","plan_id"} (plan row
  persisted already-claimed, so it is inert for /v1/confirm).
- L2/L3 /v1/confirm returns the same descriptor AFTER the existing gates:
  ownership, level non-downgrade, role gate, L3 second factor, single-use claim.
- The caller is the host backend (service-token gate): host_context.user_ref and
  host_context.roles are trusted verbatim; auth_token/api_token are ignored.

Every test patches ApiExecutionAdapter.execute and asserts it is NEVER called.
"""

import json
import os
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions
from copilot.app import app
from copilot.config import Config, validate_config

_DEV_CODE = "test-verify-999"
_HOST_CTX = {
    "session_ref": "sess-hd",
    "user_ref": "user-hd",
    "page_url": "",
    "roles": ["gamer"],
}


@pytest.fixture(autouse=True)
def host_delegated_env(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "host_delegated")
    monkeypatch.setenv("DEV_VERIFY_CODE", _DEV_CODE)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY_PATH", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    actions.reset_catalog()
    yield
    actions.reset_catalog()


def _mock_classify(action_name: str, action_args: dict) -> str:
    return json.dumps({
        "category": "action",
        "intent": f"perform {action_name}",
        "action_name": action_name,
        "action_args": action_args,
    })


def _chat(client: TestClient, message: str, host_context: dict | None = None) -> dict:
    resp = client.post(
        "/v1/chat", json={"message": message, "host_context": host_context or _HOST_CTX}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _confirm(client: TestClient, plan_id: str, code: str = "", host_context: dict | None = None):
    return client.post(
        f"/v1/confirm/{plan_id}",
        json={"host_context": host_context or _HOST_CTX, "code": code},
    )


# ── L1: chat returns the execute descriptor, plan row inert ───────────────────


def test_l1_chat_returns_execute_descriptor():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _mock_classify("search_products", {"query": "gpu"})
        with TestClient(app) as client:
            body = _chat(client, "find me a gpu")
            assert body["status"] == "execute"
            assert body["tool_name"] == "search_products"
            assert body["args"] == {"query": "gpu"}
            assert body["plan_id"]
            # No HTTP dispatched by the copilot — the host executes.
            mock_exec.assert_not_awaited()
            # The persisted L1 row is already claimed: confirm refuses it.
            resp = _confirm(client, body["plan_id"])
            assert resp.status_code == 200
            assert resp.json() == {"status": "refused", "refusal_code": "plan_not_pending"}


# ── L2: confirm gates run, then descriptor; single-use claim holds ────────────


def test_l2_confirm_returns_descriptor_single_use():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _mock_classify("update_profile", {"display_name": "Neo"})
        with TestClient(app) as client:
            body = _chat(client, "rename me to Neo")
            assert body["status"] == "needs_confirmation"
            plan_id = body["plan"]["plan_id"]

            confirmed = _confirm(client, plan_id).json()
            assert confirmed["status"] == "execute"
            assert confirmed["tool_name"] == "update_profile"
            assert confirmed["args"] == {"display_name": "Neo"}
            assert confirmed["plan_id"] == plan_id
            mock_exec.assert_not_awaited()

            # Single-use claim: a second confirm refuses.
            again = _confirm(client, plan_id).json()
            assert again == {"status": "refused", "refusal_code": "plan_not_pending"}


# ── L3: second factor still locks the descriptor ──────────────────────────────


def test_l3_verification_lock_before_descriptor():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _mock_classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            body = _chat(client, "buy 2")
            assert body["status"] == "needs_verification"
            plan_id = body["plan"]["plan_id"]

            wrong = _confirm(client, plan_id, code="nope").json()
            assert wrong == {"status": "blocked", "refusal_code": "verification_failed"}

            right = _confirm(client, plan_id, code=_DEV_CODE).json()
            assert right["status"] == "execute"
            assert right["tool_name"] == "checkout"
            assert right["args"] == {"quantity": 2}
            assert right["plan_id"] == plan_id
            mock_exec.assert_not_awaited()


# ── Identity: empty user_ref is a guest — actions refuse, confirm 401s ────────


def test_empty_user_ref_refuses_actions():
    guest_ctx = {"session_ref": "sess-hd", "user_ref": "", "roles": []}
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _mock_classify("search_products", {"query": "gpu"})
        with TestClient(app) as client:
            body = _chat(client, "find me a gpu", host_context=guest_ctx)
            assert body == {"status": "refused", "refusal_code": "authentication_required"}


def test_confirm_empty_user_ref_401():
    guest_ctx = {"session_ref": "sess-hd", "user_ref": "", "roles": []}
    with TestClient(app) as client:
        resp = _confirm(client, "some-plan", host_context=guest_ctx)
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "authentication_required"


# ── Roles: backend-asserted roles drive the manifest role gate ────────────────

_ROLE_MANIFEST = {
    "version": 1,
    "actions": [
        {
            "name": "admin_tool",
            "description": "Admin-only tool.",
            "sensitivity": "L1",
            "method": "POST",
            "path": "/api/copilot/tools/admin_tool",
            "roles": ["admin"],
        }
    ],
}


@pytest.fixture
def role_manifest(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_ROLE_MANIFEST))
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST_PATH", str(path))
    actions.reset_catalog()
    yield
    actions.reset_catalog()


def test_backend_roles_enforced(role_manifest):
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _mock_classify("admin_tool", {})
        with TestClient(app) as client:
            denied = _chat(client, "run admin tool")  # roles: ["gamer"]
            assert denied == {"status": "refused", "refusal_code": "role_not_permitted"}

            admin_ctx = {**_HOST_CTX, "roles": ["admin"]}
            allowed = _chat(client, "run admin tool", host_context=admin_ctx)
            assert allowed["status"] == "execute"
            assert allowed["tool_name"] == "admin_tool"


# ── Streaming: terminal result carries the same descriptor ────────────────────


def test_stream_terminal_result_is_descriptor():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _mock_classify("search_products", {"query": "gpu"})
        with TestClient(app) as client:
            resp = client.post(
                "/v1/chat/stream", json={"message": "find a gpu", "host_context": _HOST_CTX}
            )
            assert resp.status_code == 200
            events = [b for b in resp.text.split("\n\n") if b.strip()]
            # Action path: no token deltas, exactly one terminal result event.
            assert len(events) == 1
            assert events[0].startswith("event: result\n")
            payload = json.loads(events[0].split("data: ", 1)[1])
            assert payload["status"] == "execute"
            assert payload["tool_name"] == "search_products"
            assert payload["plan_id"]
            mock_exec.assert_not_awaited()


# ── Dispatch mode is untouched by the new fields ──────────────────────────────


def test_dispatch_mode_still_executes(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "dispatch")
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _mock_classify("search_products", {"query": "gpu"})
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": {"items": []}}
        with TestClient(app) as client:
            body = _chat(client, "find me a gpu")
            assert body["status"] == "executed"
            assert "tool_name" not in body
            mock_exec.assert_awaited_once()


# ── Config validation ─────────────────────────────────────────────────────────


def _cfg(**over) -> Config:
    base = dict(
        openrouter_api_key="",
        model="",
        host_api_base_url="",
        dev_verify_code="strong-code-123",
        plan_ttl_seconds=900,
        service_token="",
        dev_mode=True,
    )
    base.update(over)
    return Config(**base)


def test_validate_config_rejects_unknown_mode():
    with pytest.raises(RuntimeError, match="COPILOT_EXECUTION_MODE"):
        validate_config(_cfg(execution_mode="telepathy"))


def test_validate_config_host_delegated_requires_token_in_prod():
    with pytest.raises(RuntimeError, match="COPILOT_SERVICE_TOKEN"):
        validate_config(_cfg(execution_mode="host_delegated", dev_mode=False))
    # With a token it passes.
    validate_config(_cfg(execution_mode="host_delegated", dev_mode=False, service_token="s3cret"))
    # Dev mode stays open for local runs.
    validate_config(_cfg(execution_mode="host_delegated", dev_mode=True))


# ── Null tolerance: JSON null in optional fields degrades to defaults ─────────
# (Found in the m2.4 joint E2E: a null page_url / null confirm code 422'd and
# wasted the caller's confirm attempt.)


def test_null_optional_fields_tolerated():
    ctx = {
        "session_ref": "sess-hd",
        "user_ref": "user-hd",
        "page_url": None,
        "auth_token": None,
        "api_token": None,
        "roles": ["gamer"],
    }
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        mock_llm.return_value = _mock_classify("update_profile", {"display_name": "Neo"})
        with TestClient(app) as client:
            resp = client.post(
                "/v1/chat",
                json={"message": "rename me to Neo", "host_context": ctx, "history": None},
            )
            assert resp.status_code == 200, resp.text
            plan_id = resp.json()["plan"]["plan_id"]

            # L2 confirm with an explicit null code (no second factor at L2).
            resp = client.post(
                f"/v1/confirm/{plan_id}", json={"host_context": ctx, "code": None}
            )
            assert resp.status_code == 200, resp.text
            assert resp.json()["status"] == "execute"


# ── History wire format: {role, content} (contract) and {role, text} (widget) ─
# The m2.4 backend forwards contract-shaped {role, content}; without the alias
# these turns validated to text="" and were silently dropped by sanitize_history.


def test_history_accepts_content_and_text_keys():
    from copilot.app import HistoryTurn

    assert HistoryTurn(role="user", text="hi").text == "hi"
    assert HistoryTurn.model_validate({"role": "user", "content": "hi"}).text == "hi"
    # Explicit text wins over content; nulls degrade to defaults.
    both = HistoryTurn.model_validate({"role": "user", "text": "a", "content": "b"})
    assert both.text == "a"
    nulled = HistoryTurn.model_validate({"role": None, "text": None, "content": "c"})
    assert nulled.role == "" and nulled.text == "c"


def test_history_content_shape_reaches_classify():
    captured: dict = {}

    async def fake_classify(state):
        captured["history"] = state.get("history")
        return {**state, "category": "outlier"}

    with patch("copilot.graph.get_graph") as mock_graph:
        async def ainvoke(state):
            state = await fake_classify(state)
            return {**state, "agent_result_dict": {"status": "needs_clarification", "question": "?"}}
        mock_graph.return_value.ainvoke = ainvoke
        with TestClient(app) as client:
            resp = client.post("/v1/chat", json={
                "message": "how much is it?",
                "host_context": _HOST_CTX,
                "history": [{"role": "user", "content": "tell me about Wreckfest"}],
            })
            assert resp.status_code == 200, resp.text
    assert captured["history"] == [{"role": "user", "text": "tell me about Wreckfest"}]
