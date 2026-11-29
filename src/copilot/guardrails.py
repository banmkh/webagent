"""Guardrails: map action sensitivity to workflow routing.

evaluate(action) → GuardDecision
enforce_verification(level, code, verifier) → None | raises VerificationError

SecondFactorVerifier is a Protocol with three implementations:
- ChallengeVerifier — the REAL second factor: a random one-time code minted per L3
  plan, stored only as an HMAC on the plan row, delivered to the user out-of-band
  by the trusted host backend (see app.py X-Copilot-Challenge), attempt-limited.
- DevStubVerifier — DEV-ONLY static code from config (local testing without a
  delivery channel; ignored outside dev mode).
- FixedCodeVerifier(UI_L3_CODE) — L3 PAGE steps (adapter="ui"), every environment: a typed
  confirmation with the fixed code "000000", not a second factor.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from copilot.sensitivity import SensitivityLevel

if TYPE_CHECKING:
    from copilot.actions import Action


@dataclass
class GuardDecision:
    route: str                    # "execute" | "needs_confirmation" | "needs_verification"
    prompt: str                   # Human-readable instruction for the user
    consequences: list[str]       # L3 impact breakdown (empty for L1/L2)
    verification_required: bool   # True for L3


class VerificationError(Exception):
    pass


class SecondFactorVerifier(Protocol):
    def verify(self, code: str) -> bool:
        """Return True when the code is valid."""
        ...


class DevStubVerifier:
    """DEV-ONLY verifier: accepts a single static code from config.

    Never use in production — swap for a real TOTP / SMS verifier.
    """

    def __init__(self, dev_code: str) -> None:
        self._dev_code = dev_code

    def verify(self, code: str) -> bool:
        return bool(code) and code == self._dev_code


CHALLENGE_DIGITS = 6


def make_challenge_code() -> str:
    """A fresh random numeric one-time code (CSPRNG, zero-padded)."""
    return f"{secrets.randbelow(10 ** CHALLENGE_DIGITS):0{CHALLENGE_DIGITS}d}"


def hash_challenge(code: str, session_ref: str, pepper: str) -> str:
    """HMAC-SHA256 of the code, keyed by a server-side pepper and salted with the
    owning session. Only this digest is stored; the plain code never touches the
    plan store or logs. Offline brute force needs the pepper; online brute force is
    stopped by the attempt limit."""
    msg = f"{session_ref}:{code}".encode()
    return hmac.new((pepper or "dev-pepper").encode(), msg, hashlib.sha256).hexdigest()


# L3 steps on the PAGE path (DOM agent / extension, adapter="ui") have no host to deliver a
# one-time code, so since 2026-11-29 (owner decision) they are confirmed by typing this FIXED code,
# in every environment. It is a typed confirmation that anyone can know, not a second factor; the
# host-delivered challenge above stays the only real second factor (API path).
UI_L3_CODE = "000000"


class FixedCodeVerifier:
    """Accepts exactly one fixed code (constant-time compare; whitespace inside is ignored)."""

    def __init__(self, expected: str) -> None:
        self._expected = expected

    def verify(self, code: str) -> bool:
        if not code or not self._expected:
            return False
        normalized = "".join(code.split())
        return hmac.compare_digest(normalized.encode(), self._expected.encode())


class ChallengeVerifier:
    """Compares a user-supplied code against the plan's stored challenge digest
    in constant time. Digit-normalized: whitespace inside the code is ignored."""

    def __init__(self, expected_hash: str, session_ref: str, pepper: str) -> None:
        self._expected = expected_hash
        self._session_ref = session_ref
        self._pepper = pepper

    def verify(self, code: str) -> bool:
        if not code or not self._expected:
            return False
        normalized = "".join(code.split())
        candidate = hash_challenge(normalized, self._session_ref, self._pepper)
        return hmac.compare_digest(candidate, self._expected)


def evaluate(action: "Action") -> GuardDecision:
    """Map action sensitivity level to a GuardDecision."""
    level = action.sensitivity
    if level == SensitivityLevel.L1_AUTONOMOUS:
        return GuardDecision(
            route="execute",
            prompt="",
            consequences=[],
            verification_required=False,
        )
    if level == SensitivityLevel.L2_CONFIRM:
        return GuardDecision(
            route="needs_confirmation",
            prompt="Please confirm you want to proceed with this action.",
            consequences=[],
            verification_required=False,
        )
    # L3_CRITICAL
    return GuardDecision(
        route="needs_verification",
        prompt="This action is critical. Please verify with your second factor.",
        consequences=[],  # populated per-action in respond_node from plan["consequences"]
        verification_required=True,
    )


def enforce_verification(
    level: SensitivityLevel,
    code: str | None,
    verifier: SecondFactorVerifier,
) -> None:
    """Raise VerificationError when level is L3 and code is missing or invalid.

    No-ops for L1 and L2 — only L3 requires a second factor.
    """
    if level != SensitivityLevel.L3_CRITICAL:
        return
    if not code or not verifier.verify(code):
        raise VerificationError("verification_failed")
