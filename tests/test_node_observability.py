"""Silent exception→default fallbacks must LOG the exception type (never the message).

A swallowed classify exception once hid a hard 402 for hours. Each node's fallback
now emits a WARNING carrying `type(exc).__name__` only — the message may embed prompt
/ evidence text or key fragments, so it must never be logged. Verified via caplog.
"""

from unittest.mock import AsyncMock, patch

import pytest

from copilot.knowledge import ABSTAIN_ANSWER
from copilot.nodes.classify import classify_node
from copilot.nodes.evaluate import evaluate_node
from copilot.nodes.generate import generate_node

_SECRET = "boom 402 sk-secret-key-fragment"


@pytest.mark.asyncio
async def test_classify_logs_exception_type_not_message(caplog):
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = RuntimeError(_SECRET)
        with caplog.at_level("WARNING"):
            # A real query (not a greeting) so it reaches the LLM path under test.
            out = await classify_node({"message": "what is your return policy?"})

    assert out["category"] == "outlier"
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "classify LLM call failed" in msgs
    assert "RuntimeError" in msgs
    assert _SECRET not in msgs


@pytest.mark.asyncio
async def test_generate_logs_exception_type_not_message(caplog):
    state = {"message": "q", "rag_results": [{"title": "t", "text": "x"}], "citations": []}
    with patch("copilot.nodes.generate.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = RuntimeError(_SECRET)
        with caplog.at_level("WARNING"):
            out = await generate_node(state)

    assert out["answer"] == ABSTAIN_ANSWER
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "generate LLM call failed" in msgs
    assert "RuntimeError" in msgs
    assert _SECRET not in msgs


@pytest.mark.asyncio
async def test_evaluate_logs_exception_type_not_message(caplog):
    state = {"message": "q", "answer": "a", "rag_results": []}
    with patch("copilot.nodes.evaluate.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = RuntimeError(_SECRET)
        with caplog.at_level("WARNING"):
            out = await evaluate_node(state)

    assert out["eval"]["reason"] == "critic_error_fail_open"   # fail-open preserved
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "critic_parse_or_infra_error" in msgs
    assert "RuntimeError" in msgs
    assert _SECRET not in msgs
