"""The steam-clone action manifest that ships in this repo is valid.

Host-integration test: validates the concrete manifest under manifests/ against
the generic manifest engine, and that its actions (including the title->id
resolve step) build real paths.
"""

import json
import pathlib

import pytest

from copilot.action_manifest import parse_manifest, resolve_action_args
from copilot.actions import ActionBuildCtx


def _manifest_path() -> pathlib.Path:
    # tests/ is at repo-root/tests → repo root is one parent up.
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


def test_shipped_steamclone_manifest_parses():
    acts = _acts()
    assert {"topup_wallet", "redeem_key", "update_profile",
            "list_my_games", "buy_game", "get_download_link"} <= set(acts)


def test_topup_builds_body():
    call = _acts()["topup_wallet"].build({"amount": 20}, ActionBuildCtx())
    assert call.body == {"amount": 20} and call.path == "/api/wallet/topup"


def test_list_my_games_builds_get():
    call = _acts()["list_my_games"].build({}, ActionBuildCtx(user_ref="u1"))
    assert call.method == "GET" and call.path == "/api/purchases/"


def test_buy_game_advertises_title_not_id():
    """The LLM sees only `title` — game_id is resolved server-side, never supplied."""
    buy = _acts()["buy_game"]
    assert [s.name for s in buy.args] == ["title"]
    assert buy.resolve and buy.resolve["into"] == "game_id"


@pytest.mark.asyncio
async def test_buy_game_resolves_title_then_builds_purchase():
    buy = _acts()["buy_game"]
    adapter = _FakeAdapter({"items": [{"id": "wt-1", "title": "War Thunder"}]})
    args = await resolve_action_args(buy, {"title": "War Thunder"}, ActionBuildCtx(), adapter, bearer="t")
    call = buy.build(args, ActionBuildCtx())
    assert call.method == "POST" and call.path == "/api/purchases/wt-1"
    # the lookup went to the games search endpoint carrying the user's token
    assert adapter.calls[0][0].path.startswith("/api/games/?search=") and adapter.calls[0][1] == "t"
