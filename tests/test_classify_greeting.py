"""classify_node greeting short-circuit + classify token budget.

Two behaviors:
1. A message that is ENTIRELY a greeting / pleasantry gets a friendly canned
   reply with NO LLM call (warm UX, zero tokens, resilient to LLM outages).
   Anything with real content after the greeting falls through to the LLM.
2. classify_node caps its own output at cfg.classify_max_tokens (small) so
   classification survives lower credit than a full answer.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot.nodes.classify import _GREETING_REPLY, _is_greeting, classify_node
from copilot.result import STATUS_ANSWERED

_CLASSIFY_JSON = json.dumps(
    {"category": "question", "intent": "q", "action_name": "", "action_args": {}}
)


# ── _is_greeting (pure) ───────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "msg",
    [
        "hi", "Hi", "HI", "hii", "hey", "Hey!", "heyyy", "hello", "Hello.",
        "hiya", "yo", "sup", "howdy", "greetings",
        "good morning", "Good Afternoon", "good evening",
        "hi there", "hello assistant", "hey bot", "hi copilot",
        "thanks", "thank you", "thx", "ty", "cheers", "bye", "goodbye",
        "  hello!!  ", "hello?",
    ],
)
def test_is_greeting_true(msg):
    assert _is_greeting(msg) is True


@pytest.mark.parametrize(
    "msg",
    [
        "hi, how do I buy a game?",
        "hello, what is your return policy",
        "how do I get started?",
        "thanks for nothing, this is broken",  # more than a bare pleasantry
        "history of the platform",             # starts with 'hi'-ish but is a word
        "yogurt recipes",                      # starts with 'yo' but is a word
        "",
        "   ",
        "buy a game",
    ],
)
def test_is_greeting_false(msg):
    assert _is_greeting(msg) is False


# ── classify_node greeting short-circuit ──────────────────────────────────────

@pytest.mark.asyncio
async def test_greeting_short_circuits_without_llm():
    with patch(
        "copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock
    ) as mock_llm:
        out = await classify_node({"message": "hi"})
    mock_llm.assert_not_called()
    assert out["category"] == "greeting"
    assert out["status"] == STATUS_ANSWERED
    assert out["answer"] == _GREETING_REPLY


@pytest.mark.asyncio
async def test_greeting_survives_llm_outage():
    """Even if the LLM would raise, a greeting never calls it → always answers."""
    with patch(
        "copilot.nodes.classify.llm.chat_completion",
        new_callable=AsyncMock,
        side_effect=RuntimeError("upstream 402"),
    ):
        out = await classify_node({"message": "hello there"})
    assert out["status"] == STATUS_ANSWERED
    assert out["answer"] == _GREETING_REPLY


@pytest.mark.asyncio
async def test_non_greeting_falls_through_to_llm():
    with patch(
        "copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock
    ) as mock_llm:
        mock_llm.return_value = _CLASSIFY_JSON
        out = await classify_node({"message": "hi, how do I buy a game?"})
    mock_llm.assert_called_once()
    assert out["category"] == "question"


# ── classify token budget ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_classify_uses_default_classify_max_tokens(monkeypatch):
    monkeypatch.delenv("COPILOT_CLASSIFY_MAX_TOKENS", raising=False)
    with patch(
        "copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock
    ) as mock_llm:
        mock_llm.return_value = _CLASSIFY_JSON
        await classify_node({"message": "what is your return policy?"})
    _, kwargs = mock_llm.call_args
    # Default bumped 64 → 128 with conversation memory so the added standalone_query
    # field can't truncate the routing verdict.
    assert kwargs.get("max_tokens") == 128


@pytest.mark.asyncio
async def test_classify_respects_env_override(monkeypatch):
    monkeypatch.setenv("COPILOT_CLASSIFY_MAX_TOKENS", "40")
    with patch(
        "copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock
    ) as mock_llm:
        mock_llm.return_value = _CLASSIFY_JSON
        await classify_node({"message": "what is your return policy?"})
    _, kwargs = mock_llm.call_args
    assert kwargs.get("max_tokens") == 40
