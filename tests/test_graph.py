"""Tests for copilot.graph router functions and mocked graph runs."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot.graph import _after_classify, _after_guard, run_chat
from copilot.result import (
    STATUS_EXECUTED,
    STATUS_NEEDS_CLARIFICATION,
    STATUS_NEEDS_CONFIRMATION,
    STATUS_NEEDS_VERIFICATION,
    STATUS_REFUSED,
)


# ── _after_classify ───────────────────────────────────────────────────────────

def test_after_classify_action_routes_build_plan():
    assert _after_classify({"category": "action"}) == "build_plan"


def test_after_classify_question_routes_respond():
    assert _after_classify({"category": "question"}) == "respond"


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
async def test_run_chat_question_returns_answered():
    classify_resp = json.dumps({
        "category": "question",
        "intent": "what is your return policy",
        "action_name": "",
        "action_args": {},
    })

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = classify_resp
        result, _ = await run_chat({
            "message": "what is your return policy?",
            "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": ""},
        })

    assert result.status == "answered"
    assert "knowledge base" in result.answer.lower() or "not yet available" in result.answer.lower()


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
