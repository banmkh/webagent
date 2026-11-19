"""B1.0 pins (open-web-extension plan rev 2, PR1): the embedded v1 DOM-agent path, frozen BEFORE any
extension code lands. Every later extension PR must keep these green with the extension flags off —
this is the evidence behind the plan's narrowed "off-mode" claim (§0b).

Pinned:
  1. classify messages (fixed nonce) for shop_snapshot(): plain / with history / with 2 widget results
  2. parse_snapshot(shop_snapshot()) output            → tests/fixtures/ui_v1_parsed_golden.json
  3. /v1/chat JSON for one needs_confirmation + one done turn → tests/fixtures/ui_v1_chat_responses.json
  4. outcome of 6 "garbage v2" bodies under the v1 parser    → tests/fixtures/ui_v1_garbage_v2_outcomes.json
  5. render_snapshot_note() bytes with a fixed nonce
  6. tests/fixtures/dom_snapshot_v2.json exists and is frozen (used from PR3)

Regenerate ONLY with a deliberate, reviewed change to the v1 path (scratchpad gen_pins.py).
"""

import asyncio
import copy
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from copilot.config import load_config
from copilot.nodes.classify import classify_node
from copilot.ui_agent import UiSnapshotError, parse_snapshot, render_snapshot_note

from tests.test_ui_chat import AUTH, HC, client, llm_action, shop_snapshot, ui_env, widget_result  # noqa: F401

FIX = Path(__file__).parent / "fixtures"


def _state(**kw) -> dict:
    cfg = load_config()
    base = {"message": "Add the blue shirt to my cart", "host_context": HC, "history": [], "tool_results": [],
            "dom_snapshot": parse_snapshot(shop_snapshot(), cfg), "authenticated": True,
            "auth_user_ref": "user-ui", "auth_roles": [], "auth_bearer": "", "correlation_id": "pin"}
    base.update(kw)
    return base


PIN_STATES = {
    "plain": {},
    "history": {"history": [{"role": "user", "text": "show me shirts"}, {"role": "assistant", "text": "Here are the shirts."}]},
    "tool_results": {"tool_results": [
        {**widget_result(), "source": "widget"},
        {**widget_result("ui_click", 'clicked "Add Blue shirt to cart"'), "plan_id": "p2", "source": "widget"},
    ]},
}

UI_V1_PROMPT_HASHES = {
    "plain": "5da9eea32be8a0037ca7457387d80b7b0a9577433313cd11dce6f4905f595a7b",
    "history": "4e6cdac0e0f2191c4daec7c411513c5dd50b1f43059671ac6bdec30980ecd7fb",
    "tool_results": "35d861b937949d8ffda0f1ecf30c1af36e701fcd708220ff8539134a4f9a5d41",
}
RENDER_SHA = "7e8a80e8e5f58a4cd3b80b5c2502cd0fe86b9c7021181e3a0e2ca69ccca1b15b"


def _garbage() -> dict:
    s = shop_snapshot()
    valid_v2 = json.loads((FIX / "dom_snapshot_v2.json").read_text(encoding="utf-8"))
    big = copy.deepcopy(valid_v2)
    big["main_text"] = [{"id": "s1", "heading": "h", "text": "x" * 2500}]
    return {
        "v3": {**s, "v": 3},
        "thirteen_sections": {**s, "v": 2, "main_text": [{"id": f"s{i}", "heading": "", "text": "t"} for i in range(1, 14)]},
        "oversized_region": {**s, "v": 2, "regions": [{"role": "main", "label": "L" * 500}]},
        "unknown_page_type": {**s, "v": 2, "page_type": "spaceship"},
        "valid_v2": valid_v2,
        "v2_oversized_main_text": big,
    }


GARBAGE_V2 = _garbage()


def normalize_chat(body: dict) -> dict:
    """Replace volatile ids so a response can be compared byte-for-byte across runs."""
    out = json.loads(json.dumps(body))
    if isinstance(out.get("plan"), dict) and out["plan"].get("plan_id"):
        out["plan"]["plan_id"] = "<plan_id>"
    if out.get("plan_id"):
        out["plan_id"] = "<plan_id>"
    out.pop("correlation_id", None)
    return out


def _prompt_hash(state: dict) -> str:
    async def go():
        with patch("copilot.nodes.classify.secrets.token_hex", return_value="0" * 16), \
                patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
            m.return_value = '{"category":"outlier"}'
            await classify_node(dict(state))
        return m

    m = asyncio.run(go())
    return hashlib.sha256(json.dumps(m.call_args.args[0], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@pytest.mark.parametrize("key", sorted(PIN_STATES))
def test_ui_v1_prompt_hash_pinned(key):
    assert _prompt_hash(_state(**PIN_STATES[key])) == UI_V1_PROMPT_HASHES[key]


def test_ui_v1_parse_matches_golden():
    golden = json.loads((FIX / "ui_v1_parsed_golden.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(parse_snapshot(shop_snapshot(), load_config()), sort_keys=True)) == golden


def test_render_v1_byte_identical_fixed_nonce():
    note = render_snapshot_note(parse_snapshot(shop_snapshot(), load_config()), "0" * 16)
    assert hashlib.sha256(note.encode()).hexdigest() == RENDER_SHA


@pytest.mark.parametrize("name", sorted(GARBAGE_V2))
def test_garbage_v2_bodies_outcomes_pinned(name):
    golden = json.loads((FIX / "ui_v1_garbage_v2_outcomes.json").read_text(encoding="utf-8"))[name]
    try:
        got = {"ok": True, "parsed": json.loads(json.dumps(parse_snapshot(GARBAGE_V2[name], load_config()), sort_keys=True))}
    except UiSnapshotError as exc:
        got = {"ok": False, "error": type(exc).__name__}
    assert got == golden


def chat_responses(client, headers=AUTH) -> dict:
    out = {}
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = llm_action("ui_click", {"target": "e3"})
        out["needs_confirmation"] = normalize_chat(client.post(
            "/v1/chat", json={"message": "remove it", "host_context": HC, "dom_snapshot": shop_snapshot()},
            headers=headers).json())
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = json.dumps({"category": "done", "intent": "x", "action_name": "", "action_args": {},
                                     "answer": "All done."})
        out["done"] = normalize_chat(client.post(
            "/v1/chat", json={"message": "open cart", "host_context": HC, "dom_snapshot": shop_snapshot(),
                              "tool_results": [widget_result()]}, headers=headers).json())
    return out


def test_ui_v1_chat_responses_pinned(client):
    golden = json.loads((FIX / "ui_v1_chat_responses.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(chat_responses(client), sort_keys=True)) == golden


def test_dom_snapshot_v2_fixture_frozen():
    raw = (FIX / "dom_snapshot_v2.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "b8743a97ada836ac39fe39133c65bf523e408fa70f83bdf107449d20d8de4bd1"
