"""Tests for copilot.guardrails."""

import pytest

from copilot.actions import get_action
from copilot.guardrails import (
    DevStubVerifier,
    VerificationError,
    enforce_verification,
    evaluate,
)
from copilot.sensitivity import SensitivityLevel


def test_evaluate_l1_routes_execute():
    action = get_action("search_products")
    assert action is not None
    decision = evaluate(action)
    assert decision.route == "execute"
    assert decision.verification_required is False
    assert decision.consequences == []


def test_evaluate_l2_routes_needs_confirmation():
    action = get_action("update_profile")
    assert action is not None
    decision = evaluate(action)
    assert decision.route == "needs_confirmation"
    assert decision.verification_required is False


def test_evaluate_l3_routes_needs_verification():
    action = get_action("checkout")
    assert action is not None
    decision = evaluate(action)
    assert decision.route == "needs_verification"
    assert decision.verification_required is True


def test_evaluate_l3_delete_account():
    action = get_action("delete_account")
    assert action is not None
    decision = evaluate(action)
    assert decision.route == "needs_verification"
    assert decision.verification_required is True


def test_dev_stub_verifier_accepts_correct_code():
    v = DevStubVerifier("123456")
    assert v.verify("123456") is True


def test_dev_stub_verifier_rejects_wrong_code():
    v = DevStubVerifier("123456")
    assert v.verify("000000") is False
    assert v.verify("") is False


def test_dev_stub_verifier_rejects_empty_code():
    v = DevStubVerifier("123456")
    assert v.verify("") is False


def test_enforce_verification_no_op_for_l1():
    v = DevStubVerifier("123456")
    # Should not raise for L1 regardless of code
    enforce_verification(SensitivityLevel.L1_AUTONOMOUS, None, v)
    enforce_verification(SensitivityLevel.L1_AUTONOMOUS, "wrong", v)


def test_enforce_verification_no_op_for_l2():
    v = DevStubVerifier("123456")
    enforce_verification(SensitivityLevel.L2_CONFIRM, None, v)
    enforce_verification(SensitivityLevel.L2_CONFIRM, "wrong", v)


def test_enforce_verification_l3_correct_code():
    v = DevStubVerifier("123456")
    # Should not raise
    enforce_verification(SensitivityLevel.L3_CRITICAL, "123456", v)


def test_enforce_verification_l3_wrong_code_raises():
    v = DevStubVerifier("123456")
    with pytest.raises(VerificationError):
        enforce_verification(SensitivityLevel.L3_CRITICAL, "000000", v)


def test_enforce_verification_l3_none_code_raises():
    v = DevStubVerifier("123456")
    with pytest.raises(VerificationError):
        enforce_verification(SensitivityLevel.L3_CRITICAL, None, v)
