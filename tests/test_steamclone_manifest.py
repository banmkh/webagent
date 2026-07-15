"""The steam-clone action manifest that ships in this repo is valid.

Host-integration test. The manifest is DERIVED from steam-clone's published
ai-actions.json by scripts/derive_manifest.py, so action names match that
catalog's ids (purchase_game, list_games, …). Validates it parses, that
sensitivity mapped correctly, and that the title→id resolve builds real paths.
"""

import json
import pathlib

import pytest

from copilot.action_manifest import parse_manifest, resolve_action_args
from copilot.actions import ActionBuildCtx
from copilot.sensitivity import SensitivityLevel


def _manifest_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parents[1] / "manifests" / "steamclone.actions.json"


def _acts():
    return {a.name: a for a in parse_manifest(json.loads(_manifest_path().read_text()))}


class _FakeAdapter:
    def __init__(self, body):
        self._body = body
        self.calls = []

    async def execute(self, call, bearer=None):
        self.calls.append((call, bearer))
        return {"status_code": 200, "ok": True, "body": self._body}


def test_shipped_manifest_parses_and_has_core_actions():
    acts = _acts()
    assert {"list_games", "purchase_game", "topup_wallet", "redeem_key",
            "get_download_link", "list_owned", "get_balance"} <= set(acts)


def test_sensitivity_mapped_from_ai_actions_confirm():
    acts = _acts()
    # confirm/spends_money/destructive -> L3
    assert acts["purchase_game"].sensitivity == SensitivityLevel.L3_CRITICAL
    assert acts["topup_wallet"].sensitivity == SensitivityLevel.L3_CRITICAL
    assert acts["delete_game"].sensitivity == SensitivityLevel.L3_CRITICAL
    # plain read -> L1
    assert acts["list_games"].sensitivity == SensitivityLevel.L1_AUTONOMOUS
    # non-confirm write -> L2
    assert acts["update_profile"].sensitivity == SensitivityLevel.L2_CONFIRM


def test_list_games_browse_by_genre_builds_query():
    call = _acts()["list_games"].build({"genre": "action"}, ActionBuildCtx())
    assert call.method == "GET" and "genre=action" in call.path


def test_topup_builds_body():
    call = _acts()["topup_wallet"].build({"amount": 20}, ActionBuildCtx())
    assert call.body == {"amount": 20} and call.path == "/api/wallet/topup"


def test_purchase_advertises_title_not_id():
    """game_id path param became a title arg + a server-side resolve."""
    buy = _acts()["purchase_game"]
    assert [s.name for s in buy.args] == ["title"]
    assert buy.resolve and buy.resolve["into"] == "game_id"


@pytest.mark.asyncio
async def test_purchase_resolves_title_then_builds():
    buy = _acts()["purchase_game"]
    adapter = _FakeAdapter({"items": [{"id": "wt-1", "title": "War Thunder"}]})
    args = await resolve_action_args(buy, {"title": "War Thunder"}, ActionBuildCtx(), adapter, bearer="t")
    call = buy.build(args, ActionBuildCtx())
    assert call.method == "POST" and call.path == "/api/purchases/wt-1"
    assert adapter.calls[0][0].path.startswith("/api/games/?search=") and adapter.calls[0][1] == "t"
