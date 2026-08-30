"""Capabilities intent: "what can you do?" / "what tools can I use?".

- Common phrasings short-circuit BEFORE the LLM (zero tokens, works during LLM outages);
  the classify LLM may also route to `capabilities` for phrasings the regex misses.
- The list is rendered from the catalog the request plans against: the host's per-request
  `tools` verbatim (its list IS the permission), else the static registry filtered by the
  caller's verified roles. Never LLM-written, so retrieved docs can't steer it.
- Grouped by sensitivity tier so the user also learns what needs confirmation / a code.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions, capabilities
from copilot.actions import Action
from copilot.app import app
from copilot.nodes.classify import _build_system_prompt, classify_node
from copilot.result import STATUS_ANSWERED
from copilot.sensitivity import SensitivityLevel
from copilot.site_profile import DEFAULT_PROFILE


def _action(name, level, description="", roles=None):
    return Action(name=name, description=description, sensitivity=level, args=[],
                  build=lambda a, c: None, consequences=lambda a, c: [],
                  allowed_roles=frozenset(roles) if roles else None)


L1, L2, L3 = SensitivityLevel.L1_AUTONOMOUS, SensitivityLevel.L2_CONFIRM, SensitivityLevel.L3_CRITICAL
_LIST = _action("list_wishlist", L1, "Show your wishlist.")
_ADD = _action("add_to_wishlist", L2, "Add a game to your wishlist by title.")
_BUY = _action("purchase_game", L3, "Buy a game.")
_DEV = _action("create_game", L2, "Publish a new game.", roles=["dev"])


# ── detect (pure) ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("msg", [
    "what can you do?", "What can you do", "what can u do?", "what could you help me with?",
    "what can this chat do", "what can the assistant help with?", "what are you able to do?",
    "what do you support?", "what does this bot offer",
    "what tools can I use?", "what tool that i can use?", "which actions are available?",
    "what commands do you have", "what features are there?", "what options do i have?",
    "list the tools", "show me available actions", "show me my tools", "tell me all your commands",
    "what are the supported actions", "which available tools?", "what are your capabilities?",
    "how can you help me?", "help", "/help", "  HELP?  ",
])
def test_detect_true(msg):
    assert capabilities.detect(msg) is True


@pytest.mark.parametrize("msg", [
    "what can I do to get a refund?",          # about the site, not the assistant
    "help me buy a game",                       # a request, not a capability question
    "what tools does the game engine support?", # site question ("does the game engine")
    "list my games",                            # an action
    "show me the wishlist",                     # an action
    "add Palworld to my wishlist",
    "what is your refund policy",
    "which game should I buy?",
    "", "   ",
])
def test_detect_false(msg):
    assert capabilities.detect(msg) is False


# ── render / visible_actions (pure) ───────────────────────────────────────────

def test_render_groups_by_tier_in_catalog_order():
    text = capabilities.render([_BUY, _LIST, _ADD])
    assert text.index("Runs right away") < text.index("Asks you to confirm first") < text.index("verification code")
    assert "- **List wishlist** — Show your wishlist." in text
    assert "- **Add to wishlist** — Add a game to your wishlist by title." in text
    assert "- **Purchase game** — Buy a game." in text
    assert text.endswith("I can also answer questions from the site docs.")


def test_render_empty_is_docs_only():
    text = capabilities.render([])
    assert "answer questions from the site docs" in text and "No account actions" in text


def test_render_truncates_long_descriptions_and_collapses_whitespace():
    long = _action("x_y", L1, "word " * 80 + "\n\n  tail")
    line = capabilities.render([long]).splitlines()[3]
    assert line.startswith("- **X y** — word word") and line.endswith("…") and "\n" not in line
    assert len(line) < 170


def test_visible_actions_host_scoped_is_verbatim_even_with_roles():
    # The host already filtered; a `roles` hint on the spec must not hide it.
    assert capabilities.visible_actions([_DEV, _LIST], True, "gamer-1", ["gamer"]) == [_DEV, _LIST]


def test_visible_actions_static_applies_role_gate_for_verified_callers_only():
    assert capabilities.visible_actions([_DEV, _LIST], False, "gamer-1", ["gamer"]) == [_LIST]
    assert capabilities.visible_actions([_DEV, _LIST], False, "dev-1", ["dev"]) == [_DEV, _LIST]
    # Open deployment (no verified identity) mirrors plan_node: gate skipped.
    assert capabilities.visible_actions([_DEV, _LIST], False, "", []) == [_DEV, _LIST]


# ── classify_node ─────────────────────────────────────────────────────────────

_STATE = {"message": "what can you do?", "host_context": {}, "auth_user_ref": "gamer-1", "auth_roles": ["gamer"]}


@pytest.mark.asyncio
async def test_short_circuit_uses_request_tools_without_calling_the_llm():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        out = await classify_node({**_STATE, "tools": {"list_wishlist": _LIST, "add_to_wishlist": _ADD}})
    mock_llm.assert_not_awaited()
    assert out["category"] == "capabilities" and out["status"] == STATUS_ANSWERED
    assert "List wishlist" in out["answer"] and "Add to wishlist" in out["answer"]


@pytest.mark.asyncio
async def test_short_circuit_survives_llm_outage():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = RuntimeError("upstream down")
        out = await classify_node({**_STATE, "tools": {"list_wishlist": _LIST}})
    assert out["status"] == STATUS_ANSWERED and "List wishlist" in out["answer"]


@pytest.mark.asyncio
async def test_empty_host_catalog_is_docs_only():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock):
        out = await classify_node({**_STATE, "tools": {}})
    assert "No account actions" in out["answer"]


@pytest.mark.asyncio
async def test_llm_category_capabilities_routes_to_the_same_deterministic_reply():
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = json.dumps({"category": "capabilities", "intent": "asks what is possible",
                                            "action_name": "", "action_args": {}})
        out = await classify_node({**_STATE, "message": "so, um, is there anything you're good for here?",
                                   "tools": {"purchase_game": _BUY}})
    mock_llm.assert_awaited_once()
    assert out["category"] == "capabilities"
    assert "verification code" in out["answer"] and "Purchase game" in out["answer"]


@pytest.mark.asyncio
async def test_static_registry_path_filters_by_verified_roles():
    with patch("copilot.nodes.classify.catalog", return_value=[_DEV, _LIST]), \
         patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock):
        gamer = await classify_node({**_STATE})
        dev = await classify_node({**_STATE, "auth_user_ref": "dev-1", "auth_roles": ["dev"]})
    assert "Create game" not in gamer["answer"] and "List wishlist" in gamer["answer"]
    assert "Create game" in dev["answer"]


def test_prompt_offers_the_capabilities_category():
    prompt = _build_system_prompt(DEFAULT_PROFILE)
    assert "- capabilities: the user asks what this assistant can do" in prompt
    assert '"<action|question|capabilities|outlier>"' in prompt


# ── HTTP: host_delegated with per-request tools ───────────────────────────────

_HOST_CTX = {"session_ref": "sess-cap", "user_ref": "gamer-1", "page_url": "", "roles": ["gamer"]}
_TOOLS = [
    {"name": "list_wishlist", "description": "Show your wishlist.", "sensitivity": "L1", "args": []},
    {"name": "add_to_wishlist", "description": "Add a game to your wishlist by title.", "sensitivity": "L2",
     "args": [{"name": "title", "required": True}]},
]


@pytest.fixture
def host_delegated(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "host_delegated")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    actions.reset_catalog()
    yield
    actions.reset_catalog()


def test_chat_answers_from_the_host_catalog(host_delegated):
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        with TestClient(app) as client:
            body = client.post("/v1/chat", json={"message": "what tool that i can use?",
                                                 "host_context": _HOST_CTX, "tools": _TOOLS}).json()
    mock_llm.assert_not_awaited()
    assert body["status"] == "answered"
    assert "List wishlist" in body["answer"] and "Add to wishlist" in body["answer"]
    assert "search_products" not in body["answer"]  # static demo catalog never leaks


def test_guest_with_no_tools_gets_docs_only(host_delegated):
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock):
        with TestClient(app) as client:
            body = client.post("/v1/chat", json={"message": "what can you do?",
                                                 "host_context": {**_HOST_CTX, "user_ref": ""}, "tools": []}).json()
    assert body["status"] == "answered" and "No account actions" in body["answer"]
