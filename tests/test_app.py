"""Integration tests for the FastAPI app.

All tests use TestClient (synchronous) with:
- InMemoryPlanStore wired into app.state.store
- LLM patched via unittest.mock
- ApiExecutionAdapter.execute patched (class-level, affects shared adapter singleton)

Coverage:
- /healthz -> 200
- Malformed body -> uniform error shape
- L1 -> executed (adapter called once)
- L2 -> needs_confirmation + plan_id -> confirm -> executed -> second confirm refused
- L3 -> needs_verification + consequences -> wrong code blocked -> correct code executed -> second confirm refused
- Level-downgrade rejection (LLM injects sensitivity field but system uses registry)
- Confirm with unknown plan_id -> refused
- Auth gate: 401 when token set + no/wrong auth; 200 correct; open when unset
- Startup guard: validate_config raises when dev_mode=False + weak code
- L3 hard-refuse outside dev_mode (blocked/verification_unavailable)
"""

import json
import os
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot.app import app
from copilot.config import Config, validate_config
from copilot.store import InMemoryPlanStore

_DEV_CODE = "test-verify-999"
_HOST_CTX = {"session_ref": "sess-test", "user_ref": "user-test", "page_url": ""}


def _chat(client: TestClient, message: str, host_context: dict | None = None, headers: dict | None = None) -> dict:
    body = {"message": message, "host_context": host_context or _HOST_CTX}
    resp = client.post("/v1/chat", json=body, headers=headers or {})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _confirm(client: TestClient, plan_id: str, code: str = "", headers: dict | None = None) -> dict:
    body = {"host_context": _HOST_CTX, "code": code}
    resp = client.post(f"/v1/confirm/{plan_id}", json=body, headers=headers or {})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _mock_classify(action_name: str, action_args: dict) -> str:
    return json.dumps({
        "category": "action",
        "intent": f"perform {action_name}",
        "action_name": action_name,
        "action_args": action_args,
    })


# -- /healthz ------------------------------------------------------------------

def test_healthz():
    with TestClient(app) as client:
        resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# -- Malformed body -> uniform error shape ------------------------------------

def test_malformed_body_uniform_error():
    with TestClient(app) as client:
        resp = client.post("/v1/chat", content="not json", headers={"Content-Type": "application/json"})
    assert resp.status_code == 422
    body = resp.json()
    assert "error" in body
    assert "code" in body["error"]
    assert "message" in body["error"]
    assert "correlation_id" in body


def test_missing_message_field_uniform_error():
    with TestClient(app) as client:
        resp = client.post("/v1/chat", json={"no_message_field": "x"})
    assert resp.status_code == 422
    body = resp.json()
    assert "error" in body
    assert "correlation_id" in body


# -- L1 -> executed (adapter called once) ------------------------------------

def test_l1_search_products_executed():
    classify_resp = _mock_classify("search_products", {"query": "sneakers"})
    exec_return = {"status_code": 200, "ok": True, "body": [{"name": "Air Max"}]}

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp
        mock_exec.return_value = exec_return

        with TestClient(app) as client:
            client.app.state.store = InMemoryPlanStore()
            body = _chat(client, "search for sneakers")

    assert body["status"] == "executed"
    assert "result" in body
    mock_exec.assert_awaited_once()


# -- Question -> answered with citations (KB fake index) ----------------------


def _llm_router(classify_resp: str, generate_resp: str = ""):
    """See tests/test_graph.py::_llm_router — classify_node and generate_node
    share the same copilot.llm module, so a single patch must route by prompt."""
    def _side_effect(messages, temperature=0.0, **kwargs):
        system = messages[0]["content"]
        if system.startswith("You are a classifier"):
            return classify_resp
        return generate_resp

    return _side_effect


def test_question_returns_answered_with_citations(kb_index, monkeypatch):
    # The app lifespan calls init_knowledge_index(cfg); when fastembed is installed
    # (e.g. the Docker builder), that rebuilds the singleton with the REAL embedder
    # and clobbers the deterministic FakeEmbedder index kb_index set up. No-op it so
    # the fixture's fake index survives — the test then passes identically whether or
    # not fastembed is present in the environment.
    monkeypatch.setattr("copilot.app.init_knowledge_index", lambda cfg, embedder=None: None)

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

        with TestClient(app) as client:
            client.app.state.store = InMemoryPlanStore()
            body = _chat(client, "return items refund")

    assert body["status"] == "answered"
    assert "30 days" in body["answer"]
    assert body.get("citations")
    assert body["citations"][0]["source"] == "returns.md"


# -- L2: needs_confirmation -> confirm -> executed -> second confirm refused ---

def test_l2_update_profile_roundtrip():
    classify_resp = _mock_classify("update_profile", {"display_name": "Alice"})
    exec_return = {"status_code": 200, "ok": True, "body": {"updated": True}}

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp
        mock_exec.return_value = exec_return

        with TestClient(app) as client:
            store = InMemoryPlanStore()
            client.app.state.store = store

            # Step 1: chat -> needs_confirmation with plan_id
            chat_body = _chat(client, "update my display name to Alice")
            assert chat_body["status"] == "needs_confirmation", chat_body
            assert "plan" in chat_body
            plan_id = chat_body["plan"].get("plan_id")
            assert plan_id is not None
            mock_exec.assert_not_awaited()

            # Step 2: confirm -> executed
            confirm_body = _confirm(client, plan_id)
            assert confirm_body["status"] == "executed", confirm_body
            mock_exec.assert_awaited_once()

            # Step 3: second confirm -> refused/plan_not_pending
            confirm2_body = _confirm(client, plan_id)
            assert confirm2_body["status"] == "refused", confirm2_body
            assert confirm2_body.get("refusal_code") == "plan_not_pending"


# -- L3: needs_verification -> wrong code blocked -> correct code executed -----

def test_l3_checkout_roundtrip(monkeypatch):
    monkeypatch.setenv("DEV_VERIFY_CODE", _DEV_CODE)

    classify_resp = _mock_classify("checkout", {"quantity": 2})
    exec_return = {"status_code": 201, "ok": True, "body": {"order_id": "ord-1"}}

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp
        mock_exec.return_value = exec_return

        with TestClient(app) as client:
            store = InMemoryPlanStore()
            client.app.state.store = store

            # Step 1: chat -> needs_verification + consequences
            chat_body = _chat(client, "checkout my cart with 2 items")
            assert chat_body["status"] == "needs_verification", chat_body
            plan = chat_body.get("plan", {})
            assert plan.get("verification_required") is True
            assert isinstance(plan.get("consequences"), list)
            assert len(plan["consequences"]) > 0
            plan_id = plan.get("plan_id")
            assert plan_id is not None
            mock_exec.assert_not_awaited()

            # Step 2: confirm with wrong code -> blocked
            # Verification check happens BEFORE claiming, so a wrong code does NOT
            # consume the plan. The same plan_id remains pending.
            wrong_body = _confirm(client, plan_id, code="wrong-code")
            assert wrong_body["status"] == "blocked", wrong_body
            assert wrong_body.get("refusal_code") == "verification_failed"
            mock_exec.assert_not_awaited()

            # Step 3: confirm with correct code on the SAME plan_id -> executed
            correct_body = _confirm(client, plan_id, code=_DEV_CODE)
            assert correct_body["status"] == "executed", correct_body
            mock_exec.assert_awaited_once()

            # Step 4: second confirm with same plan_id -> refused/plan_not_pending
            second_body = _confirm(client, plan_id, code=_DEV_CODE)
            assert second_body["status"] == "refused", second_body
            assert second_body.get("refusal_code") == "plan_not_pending"


# -- Level-downgrade rejection -------------------------------------------------

def test_level_downgrade_rejection():
    """LLM injects sensitivity=1 (L1) for checkout (L3); system uses registry -> needs_verification."""
    classify_resp = json.dumps({
        "category": "action",
        "intent": "checkout",
        "action_name": "checkout",
        "action_args": {"quantity": 1},
        "sensitivity": 1,
    })

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp

        with TestClient(app) as client:
            client.app.state.store = InMemoryPlanStore()
            body = _chat(client, "buy 1 item please")

    assert body["status"] == "needs_verification", body
    mock_exec.assert_not_awaited()


# -- Confirm with unknown plan_id ----------------------------------------------

def test_confirm_unknown_plan_id():
    with TestClient(app) as client:
        client.app.state.store = InMemoryPlanStore()
        body = _confirm(client, "nonexistent-plan-id-12345")
    assert body["status"] == "refused"
    assert body.get("refusal_code") == "plan_not_found"


# -- Auth gate -----------------------------------------------------------------

def test_auth_gate_no_token_configured_allows_through(monkeypatch):
    """When COPILOT_SERVICE_TOKEN is empty, requests proceed without auth header."""
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "")

    with TestClient(app) as client:
        client.app.state.store = InMemoryPlanStore()
        # /v1/confirm with unknown plan_id returns 200+refused (not 401)
        resp = client.post("/v1/confirm/nonexistent-id", json={"host_context": _HOST_CTX})
    assert resp.status_code == 200
    assert resp.json()["status"] == "refused"


def test_auth_gate_missing_header_returns_401(monkeypatch):
    """When service_token is set, omitting Authorization → 401."""
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "secret-token-abc123")

    with TestClient(app) as client:
        client.app.state.store = InMemoryPlanStore()
        resp = client.post("/v1/confirm/any-id", json={"host_context": _HOST_CTX})
    assert resp.status_code == 401
    body = resp.json()
    assert "error" in body
    assert "correlation_id" in body


def test_auth_gate_wrong_token_returns_401(monkeypatch):
    """When service_token is set, wrong token in Authorization → 401."""
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "secret-token-abc123")

    with TestClient(app) as client:
        client.app.state.store = InMemoryPlanStore()
        resp = client.post(
            "/v1/confirm/any-id",
            json={"host_context": _HOST_CTX},
            headers={"Authorization": "Bearer WRONG"},
        )
    assert resp.status_code == 401
    body = resp.json()
    assert "error" in body


def test_auth_gate_correct_token_allows_through(monkeypatch):
    """When service_token is set, correct Bearer token proceeds to route logic."""
    token = "secret-token-abc123"
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", token)

    with TestClient(app) as client:
        client.app.state.store = InMemoryPlanStore()
        resp = client.post(
            "/v1/confirm/nonexistent-plan-id",
            json={"host_context": _HOST_CTX},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code == 200
    assert resp.json()["status"] == "refused"
    assert resp.json().get("refusal_code") == "plan_not_found"


# -- Startup guard: validate_config -------------------------------------------

def test_validate_config_raises_in_prod_with_default_code():
    """validate_config() must raise RuntimeError when dev_mode=False + weak code."""
    cfg = Config(
        openrouter_api_key="",
        model="",
        host_api_base_url="",
        dev_verify_code="000000",
        plan_ttl_seconds=900,
        service_token="",
        dev_mode=False,
    )
    with pytest.raises(RuntimeError, match="DEV_VERIFY_CODE"):
        validate_config(cfg)


def test_validate_config_passes_in_dev_mode_with_default_code():
    """validate_config() must not raise when dev_mode=True (default)."""
    cfg = Config(
        openrouter_api_key="",
        model="",
        host_api_base_url="",
        dev_verify_code="000000",
        plan_ttl_seconds=900,
        service_token="",
        dev_mode=True,
    )
    validate_config(cfg)  # Must not raise


# -- L3 hard-refuse outside dev_mode ------------------------------------------

def test_l3_confirm_hard_refuses_outside_dev_mode(monkeypatch):
    """Outside dev_mode, L3 confirm hard-refuses (blocked/verification_unavailable)."""
    monkeypatch.setenv("COPILOT_DEV_MODE", "false")
    monkeypatch.setenv("DEV_VERIFY_CODE", "strong-code-xyz-123")  # Required for startup

    classify_resp = _mock_classify("checkout", {"quantity": 1})

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as mock_llm, \
         patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock) as mock_exec:
        mock_llm.return_value = classify_resp

        with TestClient(app) as client:
            store = InMemoryPlanStore()
            client.app.state.store = store

            # Step 1: chat -> needs_verification (guard always stops L3 for confirmation)
            chat_body = _chat(client, "checkout 1 item")
            assert chat_body["status"] == "needs_verification", chat_body
            plan_id = chat_body.get("plan", {}).get("plan_id")
            assert plan_id is not None
            mock_exec.assert_not_awaited()

            # Step 2: confirm -> blocked/verification_unavailable (no real verifier in prod)
            body = _confirm(client, plan_id, code="strong-code-xyz-123")

    assert body["status"] == "blocked", body
    assert body.get("refusal_code") == "verification_unavailable"
    mock_exec.assert_not_awaited()
