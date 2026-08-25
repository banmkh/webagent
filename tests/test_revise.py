"""Slice D: editable confirm params — POST /v1/revise/{plan_id}.

Security contract under test: a user edit NEVER mutates the pending plan.
- The edited args become a brand-new plan through the same required-check +
  action.build() (allow-list / IDOR) validation as LLM args.
- The original plan is consumed atomically (single-use), so edit-vs-confirm
  races resolve to exactly one winner.
- An INVALID edit refuses without consuming anything — the original card stays
  usable.
- Sensitivity is re-read from the registry (non-downgrade by construction) and
  an L3 replacement still demands the second factor at its own confirm.
- Fresh-context re-verify: ownership (session_ref), identity (host_delegated
  user_ref), and roles are checked from the revise request's own host_context.

Runs in host_delegated mode (the deployed configuration) except the final
dispatch-mode test.
"""

import json
import os
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions
from copilot.app import app

_DEV_CODE = "test-verify-999"
_HOST_CTX = {
    "session_ref": "sess-rev",
    "user_ref": "user-rev",
    "page_url": "",
    "roles": ["gamer"],
}


@pytest.fixture(autouse=True)
def revise_env(monkeypatch):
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


def _revise(client: TestClient, plan_id: str, args: dict, host_context: dict | None = None):
    return client.post(
        f"/v1/revise/{plan_id}",
        json={"args": args, "host_context": host_context or _HOST_CTX},
    )


def _l2_plan(client: TestClient, mock_llm) -> dict:
    mock_llm.return_value = _mock_classify("update_profile", {"display_name": "Neo"})
    body = _chat(client, "rename me to Neo")
    assert body["status"] == "needs_confirmation"
    return body["plan"]


# ── Happy path: edit → new plan, old plan consumed, edit executes ─────────────


def test_l2_revise_creates_new_plan_and_consumes_old():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            old_id = plan["plan_id"]
            # Chat-issued cards carry the edit-form metadata.
            spec_names = {s["name"] for s in plan["editable_args"]}
            assert spec_names == {"display_name", "email"}

            revised = _revise(client, old_id, {"display_name": "Trinity"}).json()
            assert revised["status"] == "needs_confirmation"
            new_plan = revised["plan"]
            assert new_plan["plan_id"] != old_id
            assert new_plan["revised_from"] == old_id
            assert new_plan["action_name"] == "update_profile"
            assert new_plan["action_args"] == {"display_name": "Trinity"}
            assert new_plan["sensitivity"] == 2
            assert {s["name"] for s in new_plan["editable_args"]} == {"display_name", "email"}

            # The original is consumed — confirming it refuses.
            assert _confirm(client, old_id).json() == {
                "status": "refused", "refusal_code": "plan_not_pending"
            }
            # The replacement confirms with the EDITED args.
            confirmed = _confirm(client, new_plan["plan_id"]).json()
            assert confirmed["status"] == "execute"
            assert confirmed["args"] == {"display_name": "Trinity"}
            mock_exec.assert_not_awaited()


# ── Invalid edits refuse WITHOUT consuming the original ───────────────────────


def test_idor_key_edit_refused_original_survives():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            bad = _revise(client, plan["plan_id"], {"display_name": "x", "user_id": "victim"}).json()
            assert bad == {"status": "refused", "refusal_code": "invalid_args"}
            # Original card still usable.
            assert _confirm(client, plan["plan_id"]).json()["status"] == "execute"


def test_missing_required_arg_refused_original_survives():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        mock_llm.return_value = _mock_classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            body = _chat(client, "buy 2")
            assert body["status"] == "needs_verification"
            plan_id = body["plan"]["plan_id"]
            # Dropping the required arg entirely must refuse.
            bad = _revise(client, plan_id, {}).json()
            assert bad == {"status": "refused", "refusal_code": "invalid_args"}
            # Original still pending: correct code confirms it.
            ok = _confirm(client, plan_id, code=_DEV_CODE).json()
            assert ok["status"] == "execute"


# ── Single-use interplay with confirm ─────────────────────────────────────────


def test_revise_after_confirm_refuses():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            assert _confirm(client, plan["plan_id"]).json()["status"] == "execute"
            late = _revise(client, plan["plan_id"], {"display_name": "Trinity"}).json()
            assert late == {"status": "refused", "refusal_code": "plan_not_pending"}


def test_double_revise_second_refuses():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            first = _revise(client, plan["plan_id"], {"display_name": "Trinity"}).json()
            assert first["status"] == "needs_confirmation"
            second = _revise(client, plan["plan_id"], {"display_name": "Morpheus"}).json()
            assert second == {"status": "refused", "refusal_code": "plan_not_pending"}


# ── Ownership / identity / roles re-verified on the revise request ────────────


def test_cross_session_revise_not_found():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            thief_ctx = {**_HOST_CTX, "session_ref": "sess-other"}
            stolen = _revise(client, plan["plan_id"], {"display_name": "x"}, host_context=thief_ctx).json()
            assert stolen == {"status": "refused", "refusal_code": "plan_not_found"}
            # Owner unaffected.
            assert _confirm(client, plan["plan_id"]).json()["status"] == "execute"


def test_guest_revise_401_in_host_delegated():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            guest_ctx = {"session_ref": "sess-rev", "user_ref": "", "roles": []}
            resp = _revise(client, plan["plan_id"], {"display_name": "x"}, host_context=guest_ctx)
            assert resp.status_code == 401


_ROLE_MANIFEST = {
    "version": 1,
    "actions": [
        {
            "name": "mod_tool",
            "description": "Moderator-only L2 tool.",
            "sensitivity": "L2",
            "method": "POST",
            "path": "/api/copilot/tools/mod_tool",
            "roles": ["admin"],
            "args": [{"name": "note", "required": False}],
        }
    ],
}


def test_role_gate_enforced_on_revise(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(_ROLE_MANIFEST))
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST_PATH", str(path))
    actions.reset_catalog()
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        mock_llm.return_value = _mock_classify("mod_tool", {"note": "a"})
        with TestClient(app) as client:
            admin_ctx = {**_HOST_CTX, "roles": ["admin"]}
            body = _chat(client, "run mod tool", host_context=admin_ctx)
            plan_id = body["plan"]["plan_id"]
            # A demoted/different-role context cannot revise the admin's plan.
            demoted = _revise(client, plan_id, {"note": "b"}).json()  # roles: ["gamer"]
            assert demoted == {"status": "refused", "refusal_code": "role_not_permitted"}
            # The admin can.
            ok = _revise(client, plan_id, {"note": "b"}, host_context=admin_ctx).json()
            assert ok["status"] == "needs_confirmation"


# ── L3: revise needs no code; the replacement still demands it ────────────────


def test_l3_revise_keeps_verification_lock():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = _mock_classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            body = _chat(client, "buy 2")
            assert body["status"] == "needs_verification"
            old_id = body["plan"]["plan_id"]

            revised = _revise(client, old_id, {"quantity": 3}).json()
            assert revised["status"] == "needs_verification"
            new_plan = revised["plan"]
            assert new_plan["sensitivity"] == 3
            assert new_plan["verification_required"] is True
            assert new_plan["consequences"]
            assert new_plan["action_args"] == {"quantity": 3}

            # Replacement still enforces the second factor.
            wrong = _confirm(client, new_plan["plan_id"], code="nope").json()
            assert wrong == {"status": "blocked", "refusal_code": "verification_failed"}
            right = _confirm(client, new_plan["plan_id"], code=_DEV_CODE).json()
            assert right["status"] == "execute"
            assert right["args"] == {"quantity": 3}
            mock_exec.assert_not_awaited()


# ── Null tolerance mirrors chat/confirm ───────────────────────────────────────


def test_revise_tolerates_json_nulls():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            resp = client.post(
                f"/v1/revise/{plan['plan_id']}",
                json={"args": None, "host_context": None},
            )
            # Null args degrade to {} (fails required/ownership checks downstream,
            # never a 422); null host_context → guest → 401 in host_delegated.
            assert resp.status_code in (200, 401)
            assert resp.status_code == 401


# ── Dispatch mode: revise → confirm executes the EDITED args over HTTP ────────


def test_dispatch_mode_revise_then_confirm_executes(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "dispatch")
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": {"ok": True}}
        with TestClient(app) as client:
            plan = _l2_plan(client, mock_llm)
            revised = _revise(client, plan["plan_id"], {"display_name": "Trinity"}).json()
            assert revised["status"] == "needs_confirmation"
            confirmed = _confirm(client, revised["plan"]["plan_id"]).json()
            assert confirmed["status"] == "executed"
            mock_exec.assert_awaited()
            call = mock_exec.await_args.args[0]
            assert call.body == {"display_name": "Trinity"}
