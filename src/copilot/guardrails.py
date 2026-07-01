"""Guardrails: map action sensitivity to workflow routing.

evaluate(action) → GuardDecision
enforce_verification(level, code, verifier) → None | raises VerificationError

SecondFactorVerifier is a Protocol; DevStubVerifier is a DEV-ONLY implementation
that accepts a static code from config. Swap for a real TOTP / SMS verifier in
production.
"""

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
