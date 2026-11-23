"""Capabilities intent: "what can you do?" / "what tools can I use?".

Answered DETERMINISTICALLY from the action catalog the request was planned against — the
host's per-request `tools` when present (host_delegated), else the static registry filtered
by the caller's verified roles. No LLM call writes this text: the Q&A generator is built
without the catalog on purpose (retrieved docs must never steer actions), and rendering the
list ourselves keeps it exact, free, and immune to prompt injection.

`detect()` is a tight, anchored regex pre-check (like the greeting short-circuit) so the
common phrasings never pay a planner round-trip; the classify LLM may also return the
`capabilities` category for phrasings the regex does not cover.
"""

import re
from collections.abc import Iterable

from copilot.actions import Action
from copilot.sensitivity import SensitivityLevel

# Anchored ^…$ and always about the ASSISTANT / its tools — "what can I do to get a refund?"
# or "help me buy a game" fall through to real classification.
_SUBJECT = r"(?:you|u|this\s+(?:chat|bot|assistant|copilot|helpdesk)|the\s+(?:bot|assistant|copilot|helpdesk))"
_NOUNS = r"(?:tools?|actions?|commands?|features?|capabilities|options?)"
_CAPABILITY_RE = re.compile(
    r"^\s*(?:"
    r"/?help|"
    rf"(?:what|which)\s+{_NOUNS}\s+(?:that\s+)?(?:(?:can|could|do|does|are|am|is)\s+)?"
    rf"(?:i|we|you|u|available|supported|there|{_SUBJECT})\b.*|"
    rf"what\s+(?:can|could|are|is)\s+{_SUBJECT}\s+(?:do|help(?:\s+(?:me\s+)?with)?|able\s+to\s+do|capable\s+of|for)\b.*|"
    rf"what\s+(?:do|does)\s+{_SUBJECT}\s+(?:support|offer|do)\b.*|"
    rf"(?:list|show(?:\s+me)?|tell\s+me)\s+(?:all\s+)?(?:the\s+|your\s+|my\s+|available\s+|supported\s+)*{_NOUNS}\b.*|"
    rf"(?:what|which)\s+(?:are\s+)?(?:the\s+|your\s+|my\s+)?(?:available|supported)\s+{_NOUNS}\b.*|"
    rf"what\s+(?:are\s+)?your\s+{_NOUNS}\b.*|"
    r"how\s+can\s+you\s+help(?:\s+me)?"
    r")[\s?!.]*$",
    re.IGNORECASE,
)

_MAX_DESCRIPTION = 140
_NO_ACTIONS_REPLY = (
    "Right now I can answer questions from the site docs. "
    "No account actions are available in this session."
)
# Extension (personal principal on any site): what the agent can do is defined by the PAGE, not by
# a host catalog — so the embedded "site docs / no account actions" text was wrong there.
EXTENSION_REPLY = (
    "On this page I can:\n"
    "- **Answer questions** about what the page shows, citing the parts I used.\n"
    "- **Operate the page** for you: fill fields, choose options, click buttons and links "
    "(search, filters, opening items). Simple steps run right away; anything that submits or "
    "changes data asks you to confirm first.\n"
    "- I never type passwords, card numbers or codes, and I don't solve CAPTCHAs: I hand those "
    "steps to you."
)
_TIERS = (
    (SensitivityLevel.L1_AUTONOMOUS, "Runs right away"),
    (SensitivityLevel.L2_CONFIRM, "Asks you to confirm first"),
    (SensitivityLevel.L3_CRITICAL, "Needs your confirmation and a verification code"),
)


def detect(message: str) -> bool:
    """True only when the whole message asks what the assistant can do."""
    return bool(message) and _CAPABILITY_RE.match(message) is not None


def _label(name: str) -> str:
    return name.replace("_", " ").replace("-", " ").strip().capitalize() or name


def _describe(action: Action) -> str:
    text = " ".join(action.description.split())
    if len(text) > _MAX_DESCRIPTION:
        text = text[: _MAX_DESCRIPTION - 1].rstrip() + "…"
    return f"- **{_label(action.name)}** — {text}" if text else f"- **{_label(action.name)}**"


def visible_actions(
    actions: Iterable[Action], scoped: bool, auth_user_ref: str, auth_roles: Iterable[str]
) -> list[Action]:
    """The actions the caller may use. Host-scoped lists are the permission (verbatim);
    the static registry applies the same role gate plan_node enforces (verified callers
    only — open deployments without auth show everything, mirroring the opt-in gate)."""
    if scoped or not auth_user_ref:
        return list(actions)
    roles = set(auth_roles)
    return [a for a in actions if not a.allowed_roles or (roles & set(a.allowed_roles))]


def render(actions: list[Action]) -> str:
    """Markdown reply grouped by sensitivity tier, in catalog order within a tier."""
    if not actions:
        return _NO_ACTIONS_REPLY
    parts = ["Here's what I can help you with right now:"]
    for level, heading in _TIERS:
        rows = [_describe(a) for a in actions if a.sensitivity == level]
        if rows:
            parts.append(f"**{heading}**\n" + "\n".join(rows))
    parts.append("I can also answer questions from the site docs.")
    return "\n\n".join(parts)
