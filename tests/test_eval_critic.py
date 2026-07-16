"""Tests for the groundedness/relevance critic loop (evaluate/manager nodes).

Mirrors the router idiom in test_graph.py: a single copilot.llm.chat_completion
patch with a side_effect that dispatches on the system prompt content, so
classify/generate/critic calls sharing the module attribute don't clobber
each other. The FakeEmbedder-backed kb_index fixture keeps retrieval offline
and deterministic.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot.config import load_config
from copilot.graph import run_chat
from copilot.knowledge import ABSTAIN_ANSWER
from copilot.nodes.evaluate import _FAIL_OPEN_VERDICT, evaluate_node
from copilot.nodes.generate import _build_messages, _sanitize_reason, generate_node
from copilot.site_profile import DEFAULT_PROFILE
from copilot.nodes.manager import _clamp_int, manager_node
from copilot.result import STATUS_ANSWERED


def _passing_verdict() -> str:
    return json.dumps({"answerable": True, "groundedness": 5, "relevance": 5, "reason": "ok"})


def _low_verdict(reason: str = "not grounded") -> str:
    return json.dumps({"answerable": True, "groundedness": 1, "relevance": 1, "reason": reason})


_CLASSIFY_QUESTION = json.dumps(
    {"category": "question", "intent": "return policy", "action_name": "", "action_args": {}}
)
_QUESTION_MESSAGE = {
    "message": "return items refund",
    "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
}


# ── evaluate_node ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_evaluate_node_valid_json_sets_verdict():
    verdict = {"answerable": True, "groundedness": 4, "relevance": 4, "reason": "fine"}
    with patch("copilot.nodes.evaluate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = json.dumps(verdict)
        result = await evaluate_node({"message": "q", "rag_results": [], "answer": "a"})
    assert result["eval"] == verdict


@pytest.mark.asyncio
async def test_evaluate_node_malformed_json_fails_open():
    with patch("copilot.nodes.evaluate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = "this is not json"
        result = await evaluate_node({"message": "q", "rag_results": [], "answer": "a"})
    assert result["eval"] == _FAIL_OPEN_VERDICT


@pytest.mark.asyncio
async def test_evaluate_node_infra_error_fails_open():
    with patch("copilot.nodes.evaluate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = RuntimeError("openrouter down")
        result = await evaluate_node({"message": "q", "rag_results": [], "answer": "a"})
    assert result["eval"] == _FAIL_OPEN_VERDICT


@pytest.mark.asyncio
@pytest.mark.parametrize("non_object", ["[1, 2, 3]", "true", "42", '"a string"', "null"])
async def test_evaluate_node_non_object_json_fails_open(non_object):
    # A syntactically-valid but non-object critic response must fail-open, not
    # store a non-dict on state["eval"] that would later crash manager_node.
    with patch("copilot.nodes.evaluate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = non_object
        result = await evaluate_node({"message": "q", "rag_results": [], "answer": "a"})
    assert result["eval"] == _FAIL_OPEN_VERDICT
    # And the fail-open verdict is a dict manager can safely consume.
    assert manager_node(result).get("eval_decision") in {"send", "regenerate", "abstain"}


def test_manager_tolerates_non_dict_eval(monkeypatch):
    # Belt-and-suspenders: even if a non-dict somehow reaches state["eval"],
    # manager must not crash and must default to a FAIL decision (never send).
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "1")
    result = manager_node({"eval": [1, 2, 3], "eval_attempts": 0})
    assert result["eval_decision"] != "send"


@pytest.mark.asyncio
async def test_evaluate_node_empty_eval_model_passes_none(monkeypatch):
    monkeypatch.delenv("EVAL_MODEL", raising=False)
    with patch("copilot.nodes.evaluate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _passing_verdict()
        await evaluate_node({"message": "q", "rag_results": [], "answer": "a"})
    _, kwargs = mock_llm.call_args
    assert kwargs.get("model") is None


# ── manager_node: _clamp_int ─────────────────────────────────────────────────

def test_clamp_int_valid_in_range():
    assert _clamp_int(3) == 3
    assert _clamp_int(1) == 1
    assert _clamp_int(5) == 5


def test_clamp_int_out_of_range_defaults_zero():
    assert _clamp_int(0) == 0
    assert _clamp_int(6) == 0
    assert _clamp_int(-1) == 0


def test_clamp_int_wrong_type_defaults_zero():
    assert _clamp_int("5") == 0
    assert _clamp_int(None) == 0
    assert _clamp_int(True) == 0
    assert _clamp_int(3.5) == 0


# ── manager_node: thresholds ─────────────────────────────────────────────────

def test_manager_sends_when_above_threshold(monkeypatch):
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "1")
    state = {"eval": {"answerable": True, "groundedness": 4, "relevance": 4}, "eval_attempts": 0}
    result = manager_node(state)
    assert result["eval_decision"] == "send"
    assert result.get("status") != STATUS_ANSWERED


def test_manager_regenerates_when_below_threshold_and_attempts_remain(monkeypatch):
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "2")
    state = {"eval": {"answerable": True, "groundedness": 1, "relevance": 1}, "eval_attempts": 0}
    result = manager_node(state)
    assert result["eval_decision"] == "regenerate"
    assert result["eval_attempts"] == 1


def test_manager_abstains_when_attempts_exhausted(monkeypatch):
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "1")
    state = {"eval": {"answerable": True, "groundedness": 1, "relevance": 1}, "eval_attempts": 1}
    result = manager_node(state)
    assert result["eval_decision"] == "abstain"
    assert result["status"] == STATUS_ANSWERED
    assert result["answer"] == ABSTAIN_ANSWER
    assert result["citations"] == []


def test_manager_missing_groundedness_does_not_send(monkeypatch):
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "0")
    state = {"eval": {"answerable": True}, "eval_attempts": 0}
    result = manager_node(state)
    assert result["eval_decision"] != "send"


def test_manager_out_of_range_and_wrong_type_scores_do_not_send(monkeypatch):
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "0")
    state = {
        "eval": {"answerable": True, "groundedness": 99, "relevance": "high"},
        "eval_attempts": 0,
    }
    result = manager_node(state)
    assert result["eval_decision"] != "send"


# ── generate_node: repair guidance ───────────────────────────────────────────

def test_sanitize_reason_strips_control_chars_and_clamps_length():
    raw = "bad\x00\x1freason" + ("x" * 400)
    cleaned = _sanitize_reason(raw)
    assert "\x00" not in cleaned
    assert "\x1f" not in cleaned
    assert len(cleaned) <= 300


def test_build_messages_no_repair_note_by_default():
    messages = _build_messages("q", [], profile=DEFAULT_PROFILE)
    assert len(messages) == 2


def test_build_messages_includes_repair_note_when_reason_present():
    messages = _build_messages("q", [], repair_reason="not grounded", profile=DEFAULT_PROFILE)
    assert len(messages) == 3
    assert "prior attempt was rejected" in messages[2]["content"]
    assert "not grounded" in messages[2]["content"]


@pytest.mark.asyncio
async def test_generate_node_appends_repair_note_on_retry():
    with patch("copilot.nodes.generate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = "Some grounded answer."
        state = {
            "message": "q",
            "rag_results": [{"source": "a.md", "title": "A", "score": 0.9, "text": "info"}],
            "citations": [],
            "eval_attempts": 1,
            "eval": {"reason": "hallucinated a fact"},
        }
        await generate_node(state)
    messages = mock_llm.call_args.args[0]
    assert any("hallucinated a fact" in m["content"] for m in messages)


@pytest.mark.asyncio
async def test_generate_node_no_repair_note_on_first_attempt():
    with patch("copilot.nodes.generate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = "Some grounded answer."
        state = {
            "message": "q",
            "rag_results": [{"source": "a.md", "title": "A", "score": 0.9, "text": "info"}],
            "citations": [],
        }
        await generate_node(state)
    messages = mock_llm.call_args.args[0]
    assert len(messages) == 2


# ── config: EVAL_* ────────────────────────────────────────────────────────────

def test_config_eval_max_attempts_clamps_above_three(monkeypatch):
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "99")
    assert load_config().eval_max_attempts == 3


def test_config_eval_max_attempts_clamps_negative_to_zero(monkeypatch):
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "-5")
    assert load_config().eval_max_attempts == 0


def test_config_eval_enabled_parses_like_dev_mode(monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "false")
    assert load_config().eval_enabled is False
    monkeypatch.setenv("EVAL_ENABLED", "0")
    assert load_config().eval_enabled is False
    monkeypatch.setenv("EVAL_ENABLED", "true")
    assert load_config().eval_enabled is True


# ── Full graph runs ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_bounded_regenerate_calls_answerer_exactly_once_plus_max_attempts(
    kb_index, monkeypatch
):
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("EVAL_MIN", "3")
    monkeypatch.setenv("EVAL_STRONG_SCORE", "0.99")

    generate_calls = {"count": 0}

    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return _CLASSIFY_QUESTION
        if system.startswith("You are a strict quality critic"):
            return _low_verdict()
        generate_calls["count"] += 1
        return "You can return items within 30 days for a full refund."

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _side_effect
        result, _ = await run_chat(dict(_QUESTION_MESSAGE))

    assert result.status == STATUS_ANSWERED
    assert result.answer == ABSTAIN_ANSWER
    assert not result.citations
    assert generate_calls["count"] == 1 + 2  # 1 initial + EVAL_MAX_ATTEMPTS regenerations


@pytest.mark.asyncio
async def test_strong_score_short_circuits_critic(kb_index, monkeypatch):
    monkeypatch.setenv("EVAL_STRONG_SCORE", "0.1")  # FakeEmbedder top score is ~0.52

    critic_called = {"count": 0}

    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return _CLASSIFY_QUESTION
        if system.startswith("You are a strict quality critic"):
            critic_called["count"] += 1
            return _passing_verdict()
        return "You can return items within 30 days for a full refund."

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _side_effect
        result, _ = await run_chat(dict(_QUESTION_MESSAGE))

    assert critic_called["count"] == 0
    assert mock_llm.await_count == 2  # classify + generate only
    assert "30 days" in result.answer


@pytest.mark.asyncio
async def test_eval_disabled_path_unchanged(kb_index, monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "false")

    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return _CLASSIFY_QUESTION
        if system.startswith("You are a strict quality critic"):
            raise AssertionError("critic must not be called when EVAL_ENABLED=false")
        return "You can return items within 30 days for a full refund."

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _side_effect
        result, final_state = await run_chat(dict(_QUESTION_MESSAGE))

    assert result.status == STATUS_ANSWERED
    assert "30 days" in result.answer
    assert final_state.get("eval") is None
    assert final_state.get("eval_decision") is None
    assert mock_llm.await_count == 2


@pytest.mark.asyncio
async def test_no_eval_fields_leak_into_result(kb_index, monkeypatch):
    monkeypatch.setenv("EVAL_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("EVAL_MIN", "3")

    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return _CLASSIFY_QUESTION
        if system.startswith("You are a strict quality critic"):
            return _low_verdict()
        return "You can return items within 30 days for a full refund."

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _side_effect
        result, _ = await run_chat(dict(_QUESTION_MESSAGE))

    result_dict = result.to_dict()
    assert "eval" not in result_dict
    assert "reason" not in result_dict
    assert "eval_decision" not in result_dict
    assert "eval_attempts" not in result_dict
