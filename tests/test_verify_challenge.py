"""Real L3 second factor: host-delivered one-time challenge codes.

Contract under test (host_delegated mode):
- An L3 plan from /v1/chat or /v1/revise mints a random 6-digit code, stores ONLY its
  HMAC digest on the plan, and returns the code in the X-Copilot-Challenge response
  HEADER — never in the JSON body (a passthrough proxy can't leak it to the widget).
- /v1/confirm with the right code executes; a wrong code is counted; at
  COPILOT_VERIFY_MAX_ATTEMPTS the plan is burned (verification_locked) and even the
  right code no longer works (single-use consumed).
- Dev mode still accepts DEV_VERIFY_CODE as a fallback; outside dev mode only the
  challenge counts (no more verification_unavailable in host_delegated mode).
- A /v1/revise replacement of an L3 plan gets a FRESH code; the old one dies with the
  old plan. The streaming endpoint and dispatch mode issue no challenge.
- The code never appears in logs; the store never holds the plain code.
"""

import json
import logging
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot import actions, guardrails
from copilot.app import CHALLENGE_HEADER, app

_DEV_CODE = "dev-fallback-777"
_HOST_CTX = {"session_ref": "sess-v", "user_ref": "user-v", "page_url": "", "roles": ["gamer"]}


@pytest.fixture(autouse=True)
def verify_env(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "host_delegated")
    monkeypatch.setenv("DEV_VERIFY_CODE", _DEV_CODE)
    monkeypatch.setenv("COPILOT_VERIFY_PEPPER", "unit-test-pepper")
    monkeypatch.delenv("COPILOT_VERIFY_MAX_ATTEMPTS", raising=False)
    monkeypatch.delenv("COPILOT_DEV_MODE", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("COPILOT_AUTH_PUBLIC_KEY_PATH", raising=False)
    monkeypatch.delenv("COPILOT_ACTIONS_MANIFEST_PATH", raising=False)
    actions.reset_catalog()
    yield
    actions.reset_catalog()


def _classify(action_name: str, args: dict) -> str:
    return json.dumps({"category": "action", "intent": "x", "action_name": action_name, "action_args": args})


def _l3_plan(client: TestClient, headers: dict | None = None):
    """Start an L3 (checkout) plan; returns (plan_dict, challenge_code, response)."""
    resp = client.post("/v1/chat", json={"message": "buy 2", "host_context": _HOST_CTX}, headers=headers or {})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "needs_verification"
    return body["plan"], resp.headers.get(CHALLENGE_HEADER, ""), resp


def _confirm(client: TestClient, plan_id: str, code: str, headers: dict | None = None):
    return client.post(
        f"/v1/confirm/{plan_id}", json={"host_context": _HOST_CTX, "code": code}, headers=headers or {}
    ).json()


def _llm(code: str = "checkout"):
    return patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock)


# ── Issuance ─────────────────────────────────────────────────────────────────────


def test_l3_plan_issues_challenge_in_header_only():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, code, resp = _l3_plan(client)
    assert len(code) == guardrails.CHALLENGE_DIGITS and code.isdigit()
    assert code not in resp.text  # never in the body
    assert plan["verification_required"] is True
    assert plan["verification_channel"] == "host_delivered"


def test_l2_plan_has_no_challenge():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("update_profile", {"display_name": "Neo"})
        with TestClient(app) as client:
            resp = client.post("/v1/chat", json={"message": "rename", "host_context": _HOST_CTX})
    assert resp.json()["status"] == "needs_confirmation"
    assert CHALLENGE_HEADER not in resp.headers


def test_store_holds_digest_not_code():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 1})
        with TestClient(app) as client:
            plan, code, _ = _l3_plan(client)
            stored = client.app.state.store._plans[plan["plan_id"]]
    assert stored["verify_hash"] and stored["verify_hash"] != code
    assert code not in json.dumps(stored, default=str)
    assert stored["verify_hash"] == guardrails.hash_challenge(code, "sess-v", "unit-test-pepper")


# ── Confirm ──────────────────────────────────────────────────────────────────────


def test_correct_challenge_code_executes():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, code, _ = _l3_plan(client)
            body = _confirm(client, plan["plan_id"], code)
    assert body["status"] == "execute"
    assert body["tool_name"] == "checkout" and body["args"] == {"quantity": 2}


def test_code_with_spaces_is_normalized():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, code, _ = _l3_plan(client)
            spaced = f"{code[:3]} {code[3:]}"
            assert _confirm(client, plan["plan_id"], spaced)["status"] == "execute"


def test_wrong_codes_count_then_lock_and_burn(monkeypatch):
    monkeypatch.setenv("COPILOT_VERIFY_MAX_ATTEMPTS", "3")
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, code, _ = _l3_plan(client)
            wrong = "000001" if code != "000001" else "000002"
            assert _confirm(client, plan["plan_id"], wrong) == {"status": "blocked", "refusal_code": "verification_failed"}
            assert _confirm(client, plan["plan_id"], wrong) == {"status": "blocked", "refusal_code": "verification_failed"}
            # Still pending after two misses: the right code would still work here.
            assert client.app.state.store._plans[plan["plan_id"]]["status"] == "pending"
            assert _confirm(client, plan["plan_id"], wrong) == {"status": "blocked", "refusal_code": "verification_locked"}
            # Burned: even the correct code can't revive it.
            assert _confirm(client, plan["plan_id"], code) == {"status": "refused", "refusal_code": "plan_not_pending"}


def test_empty_code_counts_as_a_failure():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, _code, _ = _l3_plan(client)
            body = client.post(f"/v1/confirm/{plan['plan_id']}", json={"host_context": _HOST_CTX}).json()
            assert body == {"status": "blocked", "refusal_code": "verification_failed"}
            assert client.app.state.store._plans[plan["plan_id"]]["verify_attempts"] == 1


def test_dev_code_still_accepted_in_dev_mode():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, _code, _ = _l3_plan(client)
            assert _confirm(client, plan["plan_id"], _DEV_CODE)["status"] == "execute"


def test_prod_mode_rejects_dev_code_and_accepts_challenge(monkeypatch):
    monkeypatch.setenv("COPILOT_DEV_MODE", "false")
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "svc-token-for-prod-test")
    monkeypatch.setenv("DEV_VERIFY_CODE", "strong-code-xyz-123")
    hdr = {"Authorization": "Bearer svc-token-for-prod-test"}
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, code, _ = _l3_plan(client, headers=hdr)
            assert plan["verification_channel"] == "host_delivered"
            # The dev stub is dead outside dev mode…
            assert _confirm(client, plan["plan_id"], "strong-code-xyz-123", headers=hdr) == {
                "status": "blocked", "refusal_code": "verification_failed"
            }
            # …and the real second factor works — no more verification_unavailable.
            assert _confirm(client, plan["plan_id"], code, headers=hdr)["status"] == "execute"


# ── Revise: fresh code per replacement plan ──────────────────────────────────────


def test_revise_l3_mints_fresh_code_and_kills_old_one():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            plan, old_code, _ = _l3_plan(client)
            resp = client.post(
                f"/v1/revise/{plan['plan_id']}", json={"args": {"quantity": 3}, "host_context": _HOST_CTX}
            )
            body = resp.json()
            assert body["status"] == "needs_verification"
            new_code = resp.headers.get(CHALLENGE_HEADER, "")
            assert len(new_code) == guardrails.CHALLENGE_DIGITS and new_code not in resp.text
            assert body["plan"]["verification_channel"] == "host_delivered"
            new_id = body["plan"]["plan_id"]
            # Old plan is consumed regardless of code; old code is not valid for the new plan
            # (except in the astronomically unlikely case the two random codes collide).
            assert _confirm(client, plan["plan_id"], old_code)["refusal_code"] == "plan_not_pending"
            if old_code != new_code:
                assert _confirm(client, new_id, old_code) == {"status": "blocked", "refusal_code": "verification_failed"}
            assert _confirm(client, new_id, new_code)["status"] == "execute"


def test_revise_to_l2_sends_no_header():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("update_profile", {"display_name": "Neo"})
        with TestClient(app) as client:
            plan_id = client.post("/v1/chat", json={"message": "rename", "host_context": _HOST_CTX}).json()["plan"]["plan_id"]
            resp = client.post(f"/v1/revise/{plan_id}", json={"args": {"display_name": "Trinity"}, "host_context": _HOST_CTX})
    assert resp.json()["status"] == "needs_confirmation"
    assert CHALLENGE_HEADER not in resp.headers


# ── No-challenge paths ───────────────────────────────────────────────────────────


def test_stream_endpoint_issues_no_challenge():
    with _llm() as mock_llm:
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            resp = client.post("/v1/chat/stream", json={"message": "buy 2", "host_context": _HOST_CTX})
            assert CHALLENGE_HEADER not in resp.headers
            result_line = next(l for l in resp.text.splitlines() if l.startswith("data:") and "needs_verification" in l)
            plan = json.loads(result_line[len("data:"):])["plan"]
            assert plan["verification_channel"] == "dev_code"
            # Dev stub still works for a stream-issued plan in dev mode.
            assert _confirm(client, plan["plan_id"], _DEV_CODE)["status"] == "execute"


def test_dispatch_mode_issues_no_challenge(monkeypatch):
    monkeypatch.setenv("COPILOT_EXECUTION_MODE", "dispatch")
    with _llm() as mock_llm, patch("copilot.actions.ApiExecutionAdapter.execute", new_callable=AsyncMock):
        mock_llm.return_value = _classify("checkout", {"quantity": 2})
        with TestClient(app) as client:
            resp = client.post("/v1/chat", json={"message": "buy 2", "host_context": {"session_ref": "s", "user_ref": "u", "page_url": ""}})
    assert resp.json()["status"] == "needs_verification"
    assert CHALLENGE_HEADER not in resp.headers
    assert resp.json()["plan"]["verification_channel"] == "dev_code"


# ── Hygiene ──────────────────────────────────────────────────────────────────────


def test_code_never_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        with _llm() as mock_llm:
            mock_llm.return_value = _classify("checkout", {"quantity": 2})
            with TestClient(app) as client:
                plan, code, _ = _l3_plan(client)
                _confirm(client, plan["plan_id"], "999999" if code != "999999" else "999998")
                _confirm(client, plan["plan_id"], code)
    assert code not in caplog.text


def test_challenge_primitives():
    codes = {guardrails.make_challenge_code() for _ in range(50)}
    assert all(len(c) == guardrails.CHALLENGE_DIGITS and c.isdigit() for c in codes)
    assert len(codes) > 40  # random, not constant
    h = guardrails.hash_challenge("123456", "sess", "pepper")
    assert h != guardrails.hash_challenge("123456", "other-sess", "pepper")
    assert h != guardrails.hash_challenge("123456", "sess", "other-pepper")
    v = guardrails.ChallengeVerifier(h, "sess", "pepper")
    assert v.verify("123456") and v.verify("123 456") and not v.verify("123457") and not v.verify("")
    assert not guardrails.ChallengeVerifier("", "sess", "pepper").verify("123456")
