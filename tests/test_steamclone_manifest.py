"""The steam-clone action manifest that ships in this repo is valid.

Host-integration test: validates the concrete manifest under manifests/ against
the generic manifest engine, and that its resource-id actions build real paths.
"""

import json
import pathlib

from copilot.action_manifest import parse_manifest
from copilot.actions import ActionBuildCtx


def _manifest_path() -> pathlib.Path:
    # tests/ is at repo-root/tests → repo root is one parent up.
    return pathlib.Path(__file__).resolve().parents[1] / "manifests" / "steamclone.actions.json"


def test_shipped_steamclone_manifest_parses():
    data = json.loads(_manifest_path().read_text())
    acts = {a.name: a for a in parse_manifest(data)}
    assert {"topup_wallet", "redeem_key", "update_profile", "buy_game", "get_download_link"} <= set(acts)


def test_buy_game_builds_purchase_path():
    data = json.loads(_manifest_path().read_text())
    acts = {a.name: a for a in parse_manifest(data)}
    call = acts["buy_game"].build({"game_id": "abc"}, ActionBuildCtx(user_ref="u1"))
    assert call.method == "POST" and call.path == "/api/purchases/abc"


def test_topup_builds_body():
    data = json.loads(_manifest_path().read_text())
    acts = {a.name: a for a in parse_manifest(data)}
    call = acts["topup_wallet"].build({"amount": 20}, ActionBuildCtx())
    assert call.body == {"amount": 20} and call.path == "/api/wallet/topup"
