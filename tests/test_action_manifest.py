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
