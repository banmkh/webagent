"""Role gate: manifest-declared allowed_roles enforced server-side.

The manifest (derived from the host's ai-actions.json) declares which roles may
run each action. Enforcement is in plan_node (before a plan exists) and
run_confirm (defense in depth), against the VERIFIED roles from the signed JWT —
never client-claimed, never LLM-set. Open/dev deployments without a verified
caller skip the gate, mirroring the opt-in auth model.
"""

from unittest.mock import AsyncMock, patch

import pytest

from copilot.action_manifest import parse_manifest
from copilot.nodes.plan import plan_node
from copilot.result import STATUS_EXECUTED, STATUS_REFUSED

_MANIFEST = {
    "version": 1,
    "actions": [
        {
            "name": "dev_only_list",
            "description": "List uploads. (requires role: dev)",
            "sensitivity": "L1",
            "method": "GET",
            "path": "/api/games/my",
            "roles": ["dev"],
        },
        {
            "name": "open_action",
            "description": "No role restriction.",
            "sensitivity": "L1",
            "method": "GET",
            "path": "/api/anything",
        },
    ],
}

_ACTIONS = {a.name: a for a in parse_manifest(_MANIFEST)}


def test_manifest_roles_parsed():
    assert _ACTIONS["dev_only_list"].allowed_roles == frozenset({"dev"})
    assert _ACTIONS["open_action"].allowed_roles is None


# ── plan_node ─────────────────────────────────────────────────────────────────

def _plan_state(**over):
    state = {
        "action_name": "dev_only_list",
        "action_args": {},
        "host_context": {"session_ref": "s1", "user_ref": "u1"},
        "authenticated": True,
        "auth_user_ref": "u1",
        "auth_roles": ["gamer"],
    }
    state.update(over)
    return state


def _run_plan(state):
    with patch("copilot.nodes.plan.lookup_action", side_effect=_ACTIONS.get):
        return plan_node(state)


def test_plan_refuses_wrong_role():
    out = _run_plan(_plan_state(auth_roles=["gamer"]))
    assert out["status"] == STATUS_REFUSED
    assert out["refusal_code"] == "role_not_permitted"


def test_plan_allows_matching_role():
    out = _run_plan(_plan_state(auth_roles=["dev"]))
    assert "refusal_code" not in out or out.get("refusal_code") != "role_not_permitted"
    assert out.get("plan", {}).get("action_name") == "dev_only_list"


def test_plan_allows_unrestricted_action_any_role():
    out = _run_plan(_plan_state(action_name="open_action", auth_roles=["gamer"]))
    assert out.get("plan", {}).get("action_name") == "open_action"


def test_plan_skips_gate_for_unverified_open_mode():
    """No verified identity (open/dev deployment) → the role gate is opt-in off."""
    out = _run_plan(_plan_state(auth_user_ref="", auth_roles=[]))
    assert out.get("plan", {}).get("action_name") == "dev_only_list"


# ── run_confirm (defense in depth) ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_confirm_refuses_wrong_role():
    from copilot.graph import run_confirm
    from copilot.store import InMemoryPlanStore

    store = InMemoryPlanStore()
    plan_id = await store.create_plan(
        action_name="dev_only_list", action_args={}, sensitivity_level=1,
        session_ref="s1", correlation_id="c1", ttl_seconds=900,
    )
    with patch("copilot.graph.get_action", side_effect=_ACTIONS.get):
        result = await run_confirm(
            plan_id=plan_id, host_context={"session_ref": "s1", "user_ref": "u1"},
            code=None, store=store, correlation_id="c1", roles=("gamer",),
        )
    assert result.status == STATUS_REFUSED
    assert result.refusal_code == "role_not_permitted"


@pytest.mark.asyncio
async def test_run_confirm_allows_matching_role_and_executes():
    from copilot.graph import run_confirm
    from copilot.store import InMemoryPlanStore

    store = InMemoryPlanStore()
    plan_id = await store.create_plan(
        action_name="dev_only_list", action_args={}, sensitivity_level=1,
        session_ref="s1", correlation_id="c1", ttl_seconds=900,
    )
    mock_exec = AsyncMock(return_value={"status_code": 200, "ok": True, "body": []})
    with patch("copilot.graph.get_action", side_effect=_ACTIONS.get), \
         patch("copilot.graph.get_adapter") as mock_adapter:
        mock_adapter.return_value.execute = mock_exec
        result = await run_confirm(
            plan_id=plan_id, host_context={"session_ref": "s1", "user_ref": "u1"},
            code=None, store=store, correlation_id="c1", roles=("dev",),
        )
    assert result.status == STATUS_EXECUTED


@pytest.mark.asyncio
async def test_run_confirm_skips_gate_when_roles_none():
    """roles=None = caller not role-verified (open mode) → gate skipped."""
    from copilot.graph import run_confirm
    from copilot.store import InMemoryPlanStore

    store = InMemoryPlanStore()
    plan_id = await store.create_plan(
        action_name="dev_only_list", action_args={}, sensitivity_level=1,
        session_ref="s1", correlation_id="c1", ttl_seconds=900,
    )
    mock_exec = AsyncMock(return_value={"status_code": 200, "ok": True, "body": []})
    with patch("copilot.graph.get_action", side_effect=_ACTIONS.get), \
         patch("copilot.graph.get_adapter") as mock_adapter:
        mock_adapter.return_value.execute = mock_exec
        result = await run_confirm(
            plan_id=plan_id, host_context={"session_ref": "s1", "user_ref": "u1"},
            code=None, store=store, correlation_id="c1", roles=None,
        )
    assert result.status == STATUS_EXECUTED
