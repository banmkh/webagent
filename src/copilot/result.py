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


_MAX_ERROR_LEN = 200


def error_summary(body: Any) -> str:
    """Human-readable reason from a host API error body (best effort).

    Understands the FastAPI shapes the host backends actually return: `detail`
    as a string, or `detail` as a validation-error list of {loc, msg}. Falls
    back to `error` / `message` keys or a truncated raw string. Returns "" when
    nothing usable — the widget then shows just "<action> failed (<status>)".
    """
    if isinstance(body, str):
        return body.strip()[:_MAX_ERROR_LEN]
    if not isinstance(body, dict):
        return ""
    detail = body.get("detail")
    if isinstance(detail, str):
        return detail.strip()[:_MAX_ERROR_LEN]
    if isinstance(detail, list):
        parts: list[str] = []
        for item in detail[:3]:
            if not isinstance(item, dict):
                continue
            msg = str(item.get("msg", "")).strip()
            loc = item.get("loc")
            field = str(loc[-1]) if isinstance(loc, list) and loc else ""
            if msg:
                parts.append(f"{field}: {msg}" if field else msg)
        return "; ".join(parts)[:_MAX_ERROR_LEN]
    for key in ("error", "message"):
        val = body.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:_MAX_ERROR_LEN]
        if isinstance(val, dict):
            inner = val.get("message")
            if isinstance(inner, str) and inner.strip():
                return inner.strip()[:_MAX_ERROR_LEN]
    return ""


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
