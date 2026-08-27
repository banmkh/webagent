"""Host-declared action manifest → dynamic Action registry.

Covers template substitution (path/body/ctx), the generic IDOR guard for
declared actions, manifest validation errors, env loading, and catalog swap.
"""

import json

import pytest

from copilot.action_manifest import (
    ManifestError,
    load_manifest_actions,
    parse_manifest,
    resolve_action_args,
)
from copilot.actions import ActionBuildCtx, ActionError, get_action, reset_catalog
from copilot.sensitivity import SensitivityLevel

_MANIFEST = {
    "version": 1,
    "actions": [
        {
            "name": "topup_wallet",
            "description": "Add funds. Required: amount.",
            "sensitivity": "L2",
            "method": "POST",
            "path": "/api/wallet/topup",
            "args": [{"name": "amount", "required": True, "description": "amount"}],
            "body": {"amount": "{amount}"},
            "consequences": ["Add {amount} to your wallet"],
        },
        {
            "name": "update_profile",
            "description": "Update profile. Optional: display_name, bio.",
            "sensitivity": "L2",
            "method": "PUT",
            "path": "/api/profiles/me",
            "args": [
                {"name": "display_name", "required": False},
                {"name": "bio", "required": False},
            ],
            "body": {"display_name": "{display_name}", "bio": "{bio}"},
        },
        {
            "name": "buy_game",
            "description": "Buy a game. Required: game_id.",
            "sensitivity": "L3",
            "method": "POST",
            "path": "/api/purchases/{game_id}",
            "args": [{"name": "game_id", "required": True, "resource": True}],
            "consequences": ["Charge your wallet"],
        },
        {
            "name": "close_account",
            "description": "Delete the account.",
            "sensitivity": "L3",
            "method": "DELETE",
            "path": "/api/account",
            "body": {"actor": "{ctx.user_ref}"},
        },
    ],
}


def _actions_by_name():
    return {a.name: a for a in parse_manifest(_MANIFEST)}


# ── parse + basic shape ───────────────────────────────────────────────────────

def test_parse_builds_all_actions():
    names = {a.name for a in parse_manifest(_MANIFEST)}
    assert names == {"topup_wallet", "update_profile", "buy_game", "close_account"}


def test_sensitivity_parsed_from_short_form():
    a = _actions_by_name()
    assert a["topup_wallet"].sensitivity == SensitivityLevel.L2_CONFIRM
    assert a["buy_game"].sensitivity == SensitivityLevel.L3_CRITICAL


# ── template substitution ─────────────────────────────────────────────────────

def test_body_single_placeholder_preserves_type():
    call = _actions_by_name()["topup_wallet"].build({"amount": 25}, ActionBuildCtx())
    assert call.method == "POST"
    assert call.path == "/api/wallet/topup"
    assert call.body == {"amount": 25}  # int preserved, not "25"


def test_optional_body_fields_dropped_when_absent():
    call = _actions_by_name()["update_profile"].build({"display_name": "Alice"}, ActionBuildCtx())
    assert call.body == {"display_name": "Alice"}  # bio omitted entirely


def test_path_param_is_substituted_and_encoded():
    call = _actions_by_name()["buy_game"].build({"game_id": "a b/c"}, ActionBuildCtx())
    assert call.path == "/api/purchases/a%20b%2Fc"


def test_ctx_placeholder_resolves_to_authoritative_identifier():
    call = _actions_by_name()["close_account"].build({}, ActionBuildCtx(user_ref="u-42"))
    assert call.body == {"actor": "u-42"}


# ── IDOR / security guard ─────────────────────────────────────────────────────

def test_declared_resource_id_allowed():
    call = _actions_by_name()["buy_game"].build({"game_id": "g1"}, ActionBuildCtx())
    assert call.path == "/api/purchases/g1"


def test_undeclared_id_arg_rejected():
    with pytest.raises(ActionError, match="unexpected argument key"):
        _actions_by_name()["topup_wallet"].build({"amount": 5, "order_id": "x"}, ActionBuildCtx())


def test_identity_id_arg_rejected_even_if_extra():
    # user_id is never an allowed key on any of these actions → unknown-key rejection.
    with pytest.raises(ActionError):
        _actions_by_name()["buy_game"].build({"game_id": "g1", "user_id": "u1"}, ActionBuildCtx())


def test_required_arg_missing_raises():
    with pytest.raises(ActionError, match="required"):
        _actions_by_name()["topup_wallet"].build({}, ActionBuildCtx())


def test_ctx_cannot_be_overridden_by_arg():
    """An arg named user_ref cannot feed a {ctx.user_ref} template."""
    call = _actions_by_name()["close_account"].build({}, ActionBuildCtx(user_ref="real"))
    assert call.body["actor"] == "real"


# ── manifest validation errors ────────────────────────────────────────────────

def test_identity_arg_in_manifest_rejected():
    bad = {
        "version": 1,
        "actions": [{
            "name": "x", "description": "d", "sensitivity": "L1",
            "method": "POST", "path": "/x",
            "args": [{"name": "user_id", "required": True, "resource": True}],
        }],
    }
    with pytest.raises(ManifestError, match="identity id"):
        parse_manifest(bad)


def test_unsupported_version_rejected():
    with pytest.raises(ManifestError, match="version"):
        parse_manifest({"version": 2, "actions": []})


def test_missing_required_field_rejected():
    with pytest.raises(ManifestError, match="missing required field"):
        parse_manifest({"version": 1, "actions": [{"name": "x"}]})


def test_bad_sensitivity_rejected():
    bad = {"version": 1, "actions": [{
        "name": "x", "description": "d", "sensitivity": "L9",
        "method": "GET", "path": "/x",
    }]}
    with pytest.raises(ManifestError):
        parse_manifest(bad)


def test_duplicate_names_rejected():
    dup = {"version": 1, "actions": [
        {"name": "x", "description": "d", "sensitivity": "L1", "method": "GET", "path": "/a"},
        {"name": "x", "description": "d", "sensitivity": "L1", "method": "GET", "path": "/b"},
    ]}
    with pytest.raises(ManifestError, match="duplicate"):
        parse_manifest(dup)


# ── env loading + catalog swap ────────────────────────────────────────────────

def test_load_none_when_unconfigured(monkeypatch):
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST", raising=False)
    assert load_manifest_actions() is None


def test_load_from_inline_env(monkeypatch):
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST", json.dumps(_MANIFEST))
    acts = load_manifest_actions()
    assert acts is not None and {a.name for a in acts} == {
        "topup_wallet", "update_profile", "buy_game", "close_account"
    }


def test_load_from_file(monkeypatch, tmp_path):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(_MANIFEST))
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST_PATH", str(p))
    acts = load_manifest_actions()
    assert acts is not None and len(acts) == 4


def test_broken_manifest_fails_fast(monkeypatch):
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST", "{not json")
    with pytest.raises(ManifestError):
        load_manifest_actions()


def test_catalog_swaps_to_manifest(monkeypatch):
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST", json.dumps(_MANIFEST))
    reset_catalog()
    try:
        assert get_action("topup_wallet") is not None
        assert get_action("buy_game").sensitivity == SensitivityLevel.L3_CRITICAL
        # Demo actions are gone when a manifest is active.
        assert get_action("search_products") is None
    finally:
        monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST", raising=False)
        reset_catalog()


def test_catalog_falls_back_to_demo(monkeypatch):
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST", raising=False)
    reset_catalog()
    try:
        assert get_action("search_products") is not None  # demo fallback present
    finally:
        reset_catalog()


# ── resolve: server-side title → id lookup ────────────────────────────────────

_RESOLVE_MANIFEST = {
    "version": 1,
    "actions": [{
        "name": "buy_game",
        "description": "Buy a game by title.",
        "sensitivity": "L3",
        "method": "POST",
        "path": "/api/purchases/{game_id}",
        "args": [{"name": "title", "required": True}],
        "resolve": {
            "from": "title", "into": "game_id", "method": "GET",
            "path": "/api/games/?search={title}", "list_key": "items",
            "match_field": "title", "id_field": "id",
        },
        "consequences": ["Buy {title}"],
    }],
}


def _buy_game():
    return {a.name: a for a in parse_manifest(_RESOLVE_MANIFEST)}["buy_game"]


class _FakeAdapter:
    """Minimal ExecutionAdapter stand-in returning a canned lookup response."""

    def __init__(self, body, ok=True, status=200):
        self._body, self._ok, self._status = body, ok, status
        self.calls = []

    async def execute(self, call, bearer=None):
        self.calls.append((call, bearer))
        return {"status_code": self._status, "ok": self._ok, "body": self._body}


def test_resolve_block_parsed():
    a = _buy_game()
    assert a.resolve is not None and a.resolve["into"] == "game_id"
    # title is the only advertised arg — game_id is NOT LLM-suppliable
    assert [s.name for s in a.args] == ["title"]


def test_resolve_into_cannot_be_identity_id():
    bad = {"version": 1, "actions": [{
        "name": "x", "description": "d", "sensitivity": "L1", "method": "POST", "path": "/x/{user_id}",
        "resolve": {"from": "title", "into": "user_id", "path": "/s?q={title}"},
    }]}
    with pytest.raises(ManifestError, match="identity id"):
        parse_manifest(bad)


@pytest.mark.asyncio
async def test_resolve_exact_match_wins_over_others():
    adapter = _FakeAdapter({"items": [
        {"id": "g1", "title": "War Thunder"},
        {"id": "g2", "title": "War Thunder II"},
    ]})
    out = await resolve_action_args(_buy_game(), {"title": "war thunder"}, ActionBuildCtx(), adapter)
    assert out["game_id"] == "g1"
    # the lookup was issued with the search query, url-encoded
    assert "search=war%20thunder" in adapter.calls[0][0].path


@pytest.mark.asyncio
async def test_resolve_single_result_used():
    adapter = _FakeAdapter({"items": [{"id": "g9", "title": "Solitaire Deluxe"}]})
    out = await resolve_action_args(_buy_game(), {"title": "solitaire"}, ActionBuildCtx(), adapter)
    assert out["game_id"] == "g9"


@pytest.mark.asyncio
async def test_resolve_ambiguous_raises():
    adapter = _FakeAdapter({"items": [
        {"id": "g1", "title": "Halo"}, {"id": "g2", "title": "Halo 2"},
    ]})
    with pytest.raises(ActionError, match="ambiguous"):
        await resolve_action_args(_buy_game(), {"title": "hal"}, ActionBuildCtx(), adapter)


@pytest.mark.asyncio
async def test_resolve_not_found_raises():
    adapter = _FakeAdapter({"items": []})
    with pytest.raises(ActionError, match="no match"):
        await resolve_action_args(_buy_game(), {"title": "nope"}, ActionBuildCtx(), adapter)


@pytest.mark.asyncio
async def test_resolve_lookup_failure_raises():
    adapter = _FakeAdapter({}, ok=False, status=500)
    with pytest.raises(ActionError, match="failed"):
        await resolve_action_args(_buy_game(), {"title": "x"}, ActionBuildCtx(), adapter)


@pytest.mark.asyncio
async def test_resolve_missing_from_arg_raises():
    adapter = _FakeAdapter({"items": [{"id": "g1", "title": "x"}]})
    with pytest.raises(ActionError, match="required to resolve"):
        await resolve_action_args(_buy_game(), {}, ActionBuildCtx(), adapter)


@pytest.mark.asyncio
async def test_resolve_forwards_bearer():
    adapter = _FakeAdapter({"items": [{"id": "g1", "title": "x"}]})
    await resolve_action_args(_buy_game(), {"title": "x"}, ActionBuildCtx(), adapter, bearer="tok-1")
    assert adapter.calls[0][1] == "tok-1"


@pytest.mark.asyncio
async def test_resolve_passthrough_when_no_resolve():
    # topup_wallet has no resolve block → args returned unchanged, no adapter call
    topup = {a.name: a for a in parse_manifest(_MANIFEST)}["topup_wallet"]
    adapter = _FakeAdapter({})
    out = await resolve_action_args(topup, {"amount": 5}, ActionBuildCtx(), adapter)
    assert out == {"amount": 5} and adapter.calls == []


@pytest.mark.asyncio
async def test_resolve_then_build_produces_purchase_path():
    action = _buy_game()
    adapter = _FakeAdapter({"items": [{"id": "abc123", "title": "War Thunder"}]})
    args = await resolve_action_args(action, {"title": "War Thunder"}, ActionBuildCtx(), adapter)
    call = action.build(args, ActionBuildCtx())
    assert call.method == "POST" and call.path == "/api/purchases/abc123"


@pytest.mark.asyncio
async def test_resolve_overwrites_any_injected_id():
    """A crafted game_id in args is overwritten by the trusted lookup result."""
    action = _buy_game()
    adapter = _FakeAdapter({"items": [{"id": "cheap", "title": "Cheap Game"}]})
    args = await resolve_action_args(
        action, {"title": "Cheap Game", "game_id": "expensive-freebie"}, ActionBuildCtx(), adapter
    )
    assert args["game_id"] == "cheap"


# --- enum (closed-set) args: rendered to the LLM, enforced before the host sees them ----

_ENUM_MANIFEST = {
    "version": 1,
    "actions": [
        {
            "name": "gen_text",
            "description": "Generate text.",
            "sensitivity": "L1",
            "method": "POST",
            "path": "/api/copilot/tools/gen_text",
            "args": [
                {"name": "title", "required": True},
                {"name": "length", "required": False, "enum": ["short", "medium", "long"]},
            ],
        }
    ],
}


def test_enum_arg_parsed_rendered_and_enforced(tmp_path, monkeypatch):
    import json as _json

    from copilot import actions as _actions
    from copilot.actions import ActionBuildCtx, ActionError, editable_arg_specs, get_action
    from copilot.nodes.classify import _build_system_prompt
    from copilot.site_profile import site_profile

    path = tmp_path / "m.json"
    path.write_text(_json.dumps(_ENUM_MANIFEST))
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST_PATH", str(path))
    _actions.reset_catalog()
    try:
        action = get_action("gen_text")
        assert action is not None
        assert next(a for a in action.args if a.name == "length").enum == ("short", "medium", "long")
        assert "length (optional, one of short|medium|long)" in _build_system_prompt(site_profile())
        assert {"name": "length", "required": False, "description": "", "enum": ["short", "medium", "long"]} in editable_arg_specs(action)
        ctx = ActionBuildCtx(session_ref="s", user_ref="u")
        action.build({"title": "t", "length": "short"}, ctx)  # allowed value passes
        action.build({"title": "t"}, ctx)  # omitted optional passes
        with pytest.raises(ActionError, match="length must be one of short\\|medium\\|long"):
            action.build({"title": "t", "length": "one-line"}, ctx)
    finally:
        _actions.reset_catalog()


def test_enum_must_be_non_empty_string_list(tmp_path, monkeypatch):
    import json as _json

    from copilot import actions as _actions
    from copilot.action_manifest import ManifestError

    bad = _json.loads(_json.dumps(_ENUM_MANIFEST))
    bad["actions"][0]["args"][1]["enum"] = [1, 2]
    path = tmp_path / "m.json"
    path.write_text(_json.dumps(bad))
    monkeypatch.setenv("COPILOT_ACTIONS_MANIFEST_PATH", str(path))
    _actions.reset_catalog()
    try:
        with pytest.raises(ManifestError, match="enum must be a non-empty list of strings"):
            _actions.catalog()
    finally:
        _actions.reset_catalog()
