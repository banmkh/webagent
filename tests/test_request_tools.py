"""Per-request tool catalog (host_delegated): the HOST sends exactly the tools this user may
use; the planner plans only against them.

- `tools` on /v1/chat replaces the static registry for that request: the classify catalog
  lists exactly those tools, anything else is `unknown_action`, and the planner's own role
  gate is skipped (the host's list IS the permission).
- The chosen tool's spec is snapshotted on the plan, so /v1/confirm and /v1/revise work
  without the host resending its catalog (sensitivity/args from the snapshot).
- A catalog sent WITH confirm/revise wins: if it lacks the plan's action → role_not_permitted.
- Absent `tools` → today's behaviour (static registry + role gate). Malformed → 422.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions
from copilot.app import app

_HOST_CTX = {"session_ref": "sess-rt", "user_ref": "gamer-1", "page_url": "", "roles": ["gamer"]}
_WISHLIST = {
    "name": "add_to_wishlist", "description": "Add a game to your wishlist by title.",
    "sensitivity": "L2", "args": [{"name": "title", "required": True}],
    "consequences": ["Add {title} to your wishlist"],
}
_LIST = {"name": "list_wishlist", "description": "Show your wishlist.", "sensitivity": "L1", "args": []}
_GEN = {
    "name": "generate_game_content", "description": "Write store copy.", "sensitivity": "L1",
    "args": [{"name": "title", "required": True}, {"name": "length", "required": False, "enum": ["short", "long"]}],
}
_PURCHASE = {"name": "purchase_game", "description": "Buy a game.", "sensitivity": "L3",
             "args": [{"name": "title", "required": True}], "consequences": ["Charge your wallet for {title}"]}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "host_delegated")
    monkeypatch.setenv("DEV_VERIFY_CODE", "000000")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY_PATH", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)  # static = demo catalog
    actions.reset_catalog()
    yield
    actions.reset_catalog()


def _llm(action, args):
    return json.dumps({"category": "action", "intent": "x", "action_name": action, "action_args": args})


def _chat(client, tools, message="do it", ctx=None):
    body = {"message": message, "host_context": ctx or _HOST_CTX}
    if tools is not None:
        body["tools"] = tools
    return client.post("/v1/chat", json=body)


def _system(mock_llm):
    return next(m["content"] for m in mock_llm.await_args.args[0] if m["role"] == "system")


def test_catalog_is_exactly_the_request_tools():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("add_to_wishlist", {"title": "Palworld"})
        with TestClient(app) as client:
            body = _chat(client, [_WISHLIST, _LIST]).json()
    prompt = _system(mock_llm)
    assert "add_to_wishlist" in prompt and "list_wishlist" in prompt
    assert "search_products" not in prompt and "update_profile" not in prompt  # static demo catalog absent
    assert body["status"] == "needs_confirmation"
    assert body["plan"]["action_name"] == "add_to_wishlist"
    assert body["plan"]["sensitivity"] == 2  # from the host spec, not the LLM
    assert body["plan"]["editable_args"] == [{"name": "title", "required": True, "description": ""}]


def test_tool_outside_the_list_is_unknown_even_if_it_exists_statically():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("update_profile", {"display_name": "Neo"})  # exists in the demo catalog
        with TestClient(app) as client:
            body = _chat(client, [_WISHLIST]).json()
    assert body == {"status": "refused", "refusal_code": "unknown_action"}


def test_host_list_is_the_permission_no_planner_role_gate():
    # The host spec may carry roles the caller lacks; the planner does not second-guess it.
    spec = {**_WISHLIST, "roles": ["admin"]}
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("add_to_wishlist", {"title": "Palworld"})
        with TestClient(app) as client:
            body = _chat(client, [spec]).json()
    assert body["status"] == "needs_confirmation"


def test_l1_executes_with_descriptor_and_snapshot():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("list_wishlist", {})
        with TestClient(app) as client:
            body = _chat(client, [_WISHLIST, _LIST]).json()
            stored = client.app.state.store._plans[body["plan_id"]]
    assert body["status"] == "execute" and body["tool_name"] == "list_wishlist"
    assert stored["tool_spec"]["name"] == "list_wishlist"


def test_confirm_without_tools_uses_the_snapshot():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("add_to_wishlist", {"title": "Palworld"})
        with TestClient(app) as client:
            plan = _chat(client, [_WISHLIST]).json()["plan"]
            assert client.app.state.store._plans[plan["plan_id"]]["tool_spec"]["name"] == "add_to_wishlist"
            body = client.post(f"/v1/confirm/{plan['plan_id']}", json={"host_context": _HOST_CTX}).json()
    assert body["status"] == "execute"
    assert body["tool_name"] == "add_to_wishlist" and body["args"] == {"title": "Palworld"}


def test_confirm_with_fresh_catalog_lacking_the_action_is_refused():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("add_to_wishlist", {"title": "Palworld"})
        with TestClient(app) as client:
            plan = _chat(client, [_WISHLIST]).json()["plan"]
            refused = client.post(f"/v1/confirm/{plan['plan_id']}", json={"host_context": _HOST_CTX, "tools": [_LIST]}).json()
            assert refused == {"status": "refused", "refusal_code": "role_not_permitted"}
            # Not consumed: a confirm with the right catalog still works.
            ok = client.post(f"/v1/confirm/{plan['plan_id']}", json={"host_context": _HOST_CTX, "tools": [_WISHLIST]}).json()
    assert ok["status"] == "execute"


def test_l3_from_host_spec_demands_verification_and_snapshot_survives_revise():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("purchase_game", {"title": "DiRT Rally"})
        with TestClient(app) as client:
            body = _chat(client, [_PURCHASE]).json()
            assert body["status"] == "needs_verification"
            assert body["plan"]["consequences"] == ["Charge your wallet for DiRT Rally"]
            revised = client.post(f"/v1/revise/{body['plan']['plan_id']}",
                                  json={"args": {"title": "Portal 2"}, "host_context": _HOST_CTX}).json()
            assert revised["status"] == "needs_verification"
            new_id = revised["plan"]["plan_id"]
            assert client.app.state.store._plans[new_id]["tool_spec"]["name"] == "purchase_game"
            # Wrong code → still locked (L3 comes from the spec, not the LLM).
            blocked = client.post(f"/v1/confirm/{new_id}", json={"host_context": _HOST_CTX, "code": "nope"}).json()
            assert blocked["status"] == "blocked"
            done = client.post(f"/v1/confirm/{new_id}", json={"host_context": _HOST_CTX, "code": "000000"}).json()
    assert done["status"] == "execute" and done["args"] == {"title": "Portal 2"}


def test_enum_in_host_spec_is_rendered_and_enforced():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("generate_game_content", {"title": "X", "length": "one-line"})
        with TestClient(app) as client:
            body = _chat(client, [_GEN], ctx={**_HOST_CTX, "roles": ["dev"]}).json()
    assert "length (optional, one of short|long)" in _system(mock_llm)
    assert body["status"] == "needs_clarification" and "short|long" in body["question"]


def test_chain_callback_carries_tools_too():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("add_to_wishlist", {"title": "$result:0.title"})
        with TestClient(app) as client:
            body = client.post("/v1/chat", json={
                "message": "find it then wishlist it", "host_context": _HOST_CTX, "tools": [_WISHLIST, _LIST],
                "tool_results": [{"plan_id": "p", "tool_name": "list_wishlist", "args": {}, "ok": True, "output": {"title": "Hades"}}],
            }).json()
    assert body["status"] == "needs_confirmation" and body["plan"]["action_args"] == {"title": "Hades"}


def test_absent_tools_keeps_static_registry_and_role_gate():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("update_profile", {"display_name": "Neo"})
        with TestClient(app) as client:
            body = _chat(client, None).json()
    assert body["status"] == "needs_confirmation"
    assert "search_products" in _system(mock_llm)


@pytest.mark.parametrize("bad", [
    [{"description": "no name"}],
    [{"name": "x", "sensitivity": "L9"}],
    [{"name": "x", "args": [{"name": "user_id"}]}],
    [{"name": "x"}, {"name": "x"}],
])
def test_malformed_catalog_is_422(bad):
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock):
        with TestClient(app) as client:
            resp = _chat(client, bad)
    assert resp.status_code == 422
    # A spec missing `name` is rejected by the request model itself (invalid_request);
    # semantic problems (bad level, identity arg, duplicates) come back as invalid_tools.
    assert resp.json()["error"]["code"] in ("invalid_tools", "invalid_request")


def test_too_many_tools_is_422():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock):
        with TestClient(app) as client:
            resp = _chat(client, [{**_LIST, "name": f"t{i}"} for i in range(65)])
    assert resp.status_code == 422


def test_empty_catalog_means_no_actions():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _llm("list_wishlist", {})
        with TestClient(app) as client:
            body = _chat(client, []).json()
    assert body == {"status": "refused", "refusal_code": "unknown_action"}
