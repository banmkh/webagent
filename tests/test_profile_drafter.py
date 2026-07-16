"""F1 Phase 4c: the LLM site-profile drafter (mocked LLM — host-runnable)."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from copilot.profile_drafter import DrafterError, draft_profile

VALID = (
    '{"version":1,"name":"ShopBot","description":"the Acme Store assistant",'
    '"domain":"acme.example","tone":"friendly and concise","topic_scope":"orders and returns",'
    '"example_questions":["Where is my order?"],"out_of_scope_handling":"politely decline"}'
)


def _draft(llm_return, description="Acme Store — a shop that sells games", corpus=""):
    async def run():
        with patch("copilot.profile_drafter.llm.chat_completion", new_callable=AsyncMock) as m:
            m.return_value = llm_return
            profile = await draft_profile(description, corpus)
            return profile, m
    return asyncio.run(run())


def test_draft_parses_a_valid_profile():
    p, _ = _draft(VALID)
    assert p.name == "ShopBot" and p.domain == "acme.example"
    assert p.example_questions == ("Where is my order?",)


def test_draft_drops_model_invented_keys():
    # The model tries to smuggle an action field; the drafter drops unknown keys before validating.
    p, _ = _draft('{"version":1,"name":"X","description":"d","action_name":"delete_all","roles":["admin"]}')
    assert p.name == "X"  # parse_profile did not reject — unknown keys were filtered out


def test_draft_backfills_missing_name_and_description():
    p, _ = _draft('{"version":1,"topic_scope":"games"}', description="A cool indie game store")
    assert p.name  # backfilled with a generic assistant name
    assert p.description  # backfilled from the operator description


def test_draft_requires_a_description():
    with pytest.raises(DrafterError, match="description is required"):
        _draft(VALID, description="   ")


def test_draft_seeds_the_prompt_with_corpus():
    _, m = _draft(VALID, corpus="SAMPLE-KB-CONTENT-XYZ")
    user_msg = m.await_args.args[0][-1]["content"]
    assert "SAMPLE-KB-CONTENT-XYZ" in user_msg


def test_draft_wraps_llm_failure():
    async def run():
        with patch("copilot.profile_drafter.llm.chat_completion", new_callable=AsyncMock) as m:
            m.side_effect = RuntimeError("boom")
            await draft_profile("a description", "")
    with pytest.raises(DrafterError, match="drafter LLM call failed"):
        asyncio.run(run())
