"""AgentResult and status constants for the co-pilot agent."""

import dataclasses
from typing import Any

STATUS_ANSWERED = "answered"
STATUS_NEEDS_CLARIFICATION = "needs_clarification"
STATUS_NEEDS_CONFIRMATION = "needs_confirmation"
STATUS_NEEDS_VERIFICATION = "needs_verification"
STATUS_EXECUTED = "executed"
STATUS_REFUSED = "refused"
STATUS_BLOCKED = "blocked"

_VALID_STATUSES = frozenset([
    STATUS_ANSWERED,
    STATUS_NEEDS_CLARIFICATION,
    STATUS_NEEDS_CONFIRMATION,
    STATUS_NEEDS_VERIFICATION,
    STATUS_EXECUTED,
    STATUS_REFUSED,
    STATUS_BLOCKED,
])


@dataclasses.dataclass
class StepResult:
    action: str
    status_code: int
    ok: bool
    result: Any = None
    error: str = ""


@dataclasses.dataclass
class ExecutionResult:
    steps: list[StepResult]


@dataclasses.dataclass
class AgentResult:
    """Uniform output of every graph path."""

    status: str
    answer: str = ""
    question: str = ""
    plan: dict[str, Any] | None = None
    result: ExecutionResult | None = None
    refusal_code: str = ""
    citations: list[dict[str, str]] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"status": self.status}
        if self.answer:
            d["answer"] = self.answer
        if self.question:
            d["question"] = self.question
        if self.citations:
            d["citations"] = self.citations
        if self.plan is not None:
            d["plan"] = self.plan
        if self.result is not None:
            d["result"] = {
                "steps": [
                    {
                        "action": s.action,
                        "status_code": s.status_code,
                        "ok": s.ok,
                        **({"error": s.error} if s.error else {}),
                        **({"result": s.result} if s.result is not None else {}),
                    }
                    for s in self.result.steps
                ]
            }
        if self.refusal_code:
            d["refusal_code"] = self.refusal_code
        return d
