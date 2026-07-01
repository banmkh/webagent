"""classify_node per-role model selection (CLASSIFY_MODEL seam).

classify_node must call llm.chat_completion with model=CLASSIFY_MODEL when set,
falling back to COPILOT_MODEL when unset — so classify can target a cheaper/faster
model than the RAG answerer without touching the answerer or critic.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot.nodes.classify import classify_node

_CLASSIFY_JSON = json.dumps(
    {"category": "question", "intent": "q", "action_name": "", "action_args": {}}
)


async def _run_classify() -> dict:
    with patch(
        "copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock
    ) as mock_llm:
        mock_llm.return_value = _CLASSIFY_JSON
        await classify_node({"message": "what is your return policy?"})
    _, kwargs = mock_llm.call_args
    return kwargs


@pytest.mark.asyncio
async def test_classify_uses_classify_model_when_set(monkeypatch):
    monkeypatch.setenv("COPILOT_MODEL", "answerer/model")
    monkeypatch.setenv("CLASSIFY_MODEL", "classify/cheap-model")
    kwargs = await _run_classify()
    assert kwargs.get("model") == "classify/cheap-model"


@pytest.mark.asyncio
async def test_classify_falls_back_to_copilot_model_when_unset(monkeypatch):
    monkeypatch.setenv("COPILOT_MODEL", "answerer/model")
    monkeypatch.delenv("CLASSIFY_MODEL", raising=False)
    kwargs = await _run_classify()
    assert kwargs.get("model") == "answerer/model"
