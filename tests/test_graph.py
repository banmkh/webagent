"""Tests for copilot.graph router functions and mocked graph runs."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot.graph import (
    _after_classify,
    _after_generate,
    _after_guard,
    _after_manager,
    _after_retrieve,
    run_chat,
)
from copilot.knowledge import ABSTAIN_ANSWER
from copilot.result import (
    STATUS_ANSWERED,
    STATUS_EXECUTED,
    STATUS_NEEDS_CLARIFICATION,
    STATUS_NEEDS_CONFIRMATION,
    STATUS_NEEDS_VERIFICATION,
    STATUS_REFUSED,
)


def _llm_router(classify_resp: str, generate_resp: str = "", critic_resp: str | None = None):
    """Single chat_completion side_effect that dispatches on the system prompt.

    classify_node, generate_node, and evaluate_node all call the shared
    copilot.llm module, so patching "copilot.nodes.classify.llm.chat_completion"
    and friends separately would patch the same underlying attribute multiple
    times (last patch wins for all call sites). Route on the system prompt
    content instead. critic_resp defaults to a passing verdict so existing
    callers that don't care about the critic keep their single-shot behavior.
    """
    if critic_resp is None:
        critic_resp = json.dumps(
            {"answerable": True, "groundedness": 5, "relevance": 5, "reason": "ok"}
        )

    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return classify_resp
        if system.startswith("You are a strict quality critic"):
            return critic_resp
        return generate_resp

    return _side_effect


# ── _after_classify ───────────────────────────────────────────────────────────

def test_after_classify_action_routes_build_plan():
    assert _after_classify({"category": "action"}) == "build_plan"


def test_after_classify_question_routes_retrieve():
    assert _after_classify({"category": "question"}) == "retrieve"


def test_after_classify_outlier_routes_respond():
    assert _after_classify({"category": "outlier"}) == "respond"


def test_after_classify_empty_routes_respond():
    assert _after_classify({}) == "respond"


# ── _after_guard ──────────────────────────────────────────────────────────────

def test_after_guard_execute_route():
    state = {"guard_decision": {"route": "execute", "prompt": "", "consequences": [], "verification_required": False}}
    assert _after_guard(state) == "execute"


def test_after_guard_l2_routes_respond():
    state = {
        "status": STATUS_NEEDS_CONFIRMATION,
        "guard_decision": {"route": "needs_confirmation", "prompt": "...", "consequences": [], "verification_required": False},
    }
    assert _after_guard(state) == "respond"


def test_after_guard_l3_routes_respond():
    state = {
        "status": STATUS_NEEDS_VERIFICATION,
        "guard_decision": {"route": "needs_verification", "prompt": "...", "consequences": [], "verification_required": True},
    }
    assert _after_guard(state) == "respond"


def test_after_guard_needs_clarification_routes_respond():
    state = {"status": STATUS_NEEDS_CLARIFICATION}
    assert _after_guard(state) == "respond"


def test_after_guard_refused_routes_respond():
    state = {"status": STATUS_REFUSED}
    assert _after_guard(state) == "respond"


def test_after_guard_no_decision_routes_respond():
    state = {}
    assert _after_guard(state) == "respond"


# ── _after_retrieve ────────────────────────────────────────────────────────────

def test_after_retrieve_abstain_routes_respond():
    state = {"status": STATUS_ANSWERED, "answer": ABSTAIN_ANSWER, "citations": []}
    assert _after_retrieve(state) == "respond"


def test_after_retrieve_results_route_generate():
    state = {"rag_results": [{"source": "a.md", "title": "A", "score": 0.9, "text": "x"}]}
    assert _after_retrieve(state) == "generate"


# ── _after_generate ────────────────────────────────────────────────────────────

def test_after_generate_eval_disabled_routes_respond(monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "false")
    assert _after_generate({"rag_results": [{"score": 0.1}]}) == "respond"


def test_after_generate_strong_score_routes_respond(monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "true")
    monkeypatch.setenv("EVAL_STRONG_SCORE", "0.75")
    assert _after_generate({"rag_results": [{"score": 0.9}]}) == "respond"


def test_after_generate_weak_score_routes_evaluate(monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "true")
    monkeypatch.setenv("EVAL_STRONG_SCORE", "0.75")
    assert _after_generate({"rag_results": [{"score": 0.2}]}) == "evaluate"


def test_after_generate_no_rag_results_routes_evaluate(monkeypatch):
    monkeypatch.setenv("EVAL_ENABLED", "true")
    monkeypatch.setenv("EVAL_STRONG_SCORE", "0.75")
    assert _after_generate({}) == "evaluate"


# ── _after_manager ─────────────────────────────────────────────────────────────

def test_after_manager_regenerate_routes_generate():
    assert _after_manager({"eval_decision": "regenerate"}) == "generate"


def test_after_manager_send_routes_respond():
    assert _after_manager({"eval_decision": "send"}) == "respond"


def test_after_manager_abstain_routes_respond():
    assert _after_manager({"eval_decision": "abstain"}) == "respond"


# ── Graph runs with mocked LLM ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_chat_l1_executes():
    classify_resp = json.dumps({
        "category": "action",
        "intent": "search for products",
        "action_name": "search_products",
        "action_args": {"query": "shoes"},
    })
    exec_return = {"status_code": 200, "ok": True, "body": [{"id": "p1"}]}

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp
        mock_exec.return_value = exec_return

        state = {
            "message": "search for shoes",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
            "correlation_id": "cid-1",
        }
        result, final_state = await run_chat(state)

    assert result.status == STATUS_EXECUTED
    assert result.result is not None
    assert result.result.steps[0].ok is True
    mock_exec.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_chat_l1_forwards_auth_bearer_to_adapter():
    """The verified JWT in state.auth_bearer is forwarded on the host API call."""
    classify_resp = json.dumps({
        "category": "action",
        "intent": "search for products",
        "action_name": "search_products",
        "action_args": {"query": "shoes"},
    })
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": []}

        state = {
            "message": "search for shoes",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
            "auth_bearer": "user-jwt-xyz",
            "correlation_id": "cid-1",
        }
        await run_chat(state)

    mock_exec.assert_awaited_once()
    assert mock_exec.await_args.kwargs.get("bearer") == "user-jwt-xyz"


@pytest.mark.asyncio
async def test_run_chat_l1_no_bearer_forwards_none():
    """Absent auth_bearer → adapter called with bearer=None (anonymous host call)."""
    classify_resp = json.dumps({
        "category": "action",
        "intent": "search for products",
        "action_name": "search_products",
        "action_args": {"query": "shoes"},
    })
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": []}

        state = {
            "message": "search for shoes",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
            "correlation_id": "cid-1",
        }
        await run_chat(state)

    mock_exec.assert_awaited_once()
    assert mock_exec.await_args.kwargs.get("bearer") is None


@pytest.mark.asyncio
async def test_run_confirm_forwards_auth_bearer_to_adapter():
    """run_confirm forwards its bearer arg to the host API call (L2 path)."""
    from copilot.graph import run_confirm
    from copilot.store import InMemoryPlanStore

    store = InMemoryPlanStore()
    plan_id = await store.create_plan(
        action_name="update_profile",
        action_args={"display_name": "Alice"},
        sensitivity_level=2,
        session_ref="s1",
        correlation_id="cid-1",
        ttl_seconds=300,
    )

    with patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = {"status_code": 200, "ok": True, "body": {"updated": True}}
        result = await run_confirm(
            plan_id=plan_id,
            host_context={"session_ref": "s1", "user_ref": "u1"},
            code=None,
            store=store,
            correlation_id="cid-1",
            bearer="user-jwt-xyz",
        )

    assert result.status == STATUS_EXECUTED
    mock_exec.assert_awaited_once()
    assert mock_exec.await_args.kwargs.get("bearer") == "user-jwt-xyz"


@pytest.mark.asyncio
async def test_run_chat_question_returns_answered(kb_index):
    classify_resp = json.dumps({
        "category": "question",
        "intent": "what is your return policy",
        "action_name": "",
        "action_args": {},
    })

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _llm_router(
            classify_resp, "You can return items within 30 days for a full refund."
        )
        result, _ = await run_chat({
            "message": "return items refund",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
        })

    assert result.status == "answered"
    assert "30 days" in result.answer
    assert result.citations
    assert result.citations[0]["source"] == "returns.md"
    # classify + generate + critic: FakeEmbedder's top score is below the
    # default EVAL_STRONG_SCORE, so the critic runs once and passes (send).
    assert mock_llm.await_count == 3


@pytest.mark.asyncio
async def test_run_chat_question_abstains_when_no_kb_match(kb_index):
    classify_resp = json.dumps({
        "category": "question",
        "intent": "unrelated topic",
        "action_name": "",
        "action_args": {},
    })

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = _llm_router(classify_resp)
        result, _ = await run_chat({
            "message": "xylophone quantum wizardry nonsense",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
        })

    assert result.status == "answered"
    assert result.answer == ABSTAIN_ANSWER
    assert not result.citations
    # Only the classify call happened — retrieve abstained before generate's LLM call.
    mock_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_chat_question_never_reaches_plan_guard_store(kb_index):
    """A question never runs plan_node/guard_node/execute — verified via the
    absence of their state keys (plan/guard_decision/result) in final_state,
    plus the adapter never being invoked."""
    classify_resp = json.dumps({
        "category": "question",
        "intent": "what is your return policy",
        "action_name": "",
        "action_args": {},
    })

    with patch("copilot.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.side_effect = _llm_router(
            classify_resp, "You can return items within 30 days for a full refund."
        )
        _, final_state = await run_chat({
            "message": "return items refund",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
        })

    assert final_state.get("plan") is None
    assert final_state.get("guard_decision") is None
    assert final_state.get("result") is None
    mock_exec.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_chat_outlier_returns_needs_clarification():
    classify_resp = json.dumps({
        "category": "outlier",
        "intent": "unclear",
        "action_name": "",
        "action_args": {},
    })

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = classify_resp
        result, _ = await run_chat({
            "message": "blah blah",
            "host_context": {},
        })

    assert result.status == STATUS_NEEDS_CLARIFICATION


@pytest.mark.asyncio
async def test_run_chat_l2_returns_needs_confirmation_no_execute():
    classify_resp = json.dumps({
        "category": "action",
        "intent": "update profile",
        "action_name": "update_profile",
        "action_args": {"display_name": "Bob"},
    })

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp

        result, _ = await run_chat({
            "message": "update my display name to Bob",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
        })

    assert result.status == STATUS_NEEDS_CONFIRMATION
    mock_exec.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_chat_l3_returns_needs_verification_no_execute():
    classify_resp = json.dumps({
        "category": "action",
        "intent": "checkout",
        "action_name": "checkout",
        "action_args": {"quantity": 1},
    })

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp

        result, _ = await run_chat({
            "message": "checkout my cart",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
        })

    assert result.status == STATUS_NEEDS_VERIFICATION
    assert result.plan is not None
    assert result.plan.get("verification_required") is True
    mock_exec.assert_not_awaited()
