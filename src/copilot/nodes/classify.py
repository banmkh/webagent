"""Classify node: determines category (action/question/outlier).

Temperature 0. Parse failure / low-confidence / unknown → outlier.
The classify prompt NEVER asks the LLM for a sensitivity level or any *_id field.
"""

import json
import re

from copilot import llm
from copilot.actions import catalog
from copilot.result import STATUS_ANSWERED, STATUS_NEEDS_CLARIFICATION
from copilot.state import CopilotState


def _build_system_prompt() -> str:
    actions = catalog()
    lines: list[str] = []
    for action in actions:
        arg_parts: list[str] = []
        for spec in action.args:
            suffix = " (required)" if spec.required else " (optional)"
            arg_parts.append(spec.name + suffix)
        arg_str = ", ".join(arg_parts) if arg_parts else "none"
        lines.append(f"  - {action.name}: {action.description} | args: {arg_str}")

    action_names = "|".join(a.name for a in actions)
    actions_block = "\n".join(lines)

    return (
        "You are a classifier for an AI co-pilot widget embedded on a website. "
        "Given the user message, classify it into exactly one category.\n"
        "\n"
        "Categories:\n"
        "- action: the user wants to perform a supported action\n"
        "- question: the user has a question or needs information\n"
        "- outlier: the message is unclear, off-topic, or cannot be classified\n"
        "\n"
        "Available actions:\n"
        f"{actions_block}\n"
        "\n"
        f'Respond ONLY with a JSON object: {{"category": "<action|question|outlier>", '
        f'"intent": "<one sentence>", "action_name": "<{action_names}|>", "action_args": {{}}}}\n'
        "Rules:\n"
        "- action_name is only set when category == \"action\"\n"
        "- action_args contains only arguments explicitly stated by the user\n"
        "- NEVER include any *_id field (user_id, session_id, org_id, etc.) in action_args\n"
        "- NEVER include a sensitivity or risk field\n"
        "- Only choose \"action\" when the request clearly maps to ONE of the listed actions. "
        "If the user wants something not covered by the listed actions, use \"outlier\"."
    )


_SYSTEM_PROMPT = _build_system_prompt()


def _extract_json(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        return json.loads(m.group(0))
    raise ValueError("No JSON object found")


async def classify_node(state: CopilotState) -> CopilotState:
    """Classify the user message. On LLM/parse failure → outlier."""
    msg = state.get("message", "")
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": msg},
    ]
    try:
        raw = await llm.chat_completion(messages, temperature=0.0)
        parsed = _extract_json(raw)
        category = parsed.get("category", "outlier")
        if category not in ("action", "question", "outlier"):
            category = "outlier"
    except Exception:
        category = "outlier"
        parsed = {}

    if category == "question":
        return {
            **state,
            "category": "question",
            "status": STATUS_ANSWERED,
            "answer": (
                "The knowledge base is not yet available. "
                "Please contact support for help with your question."
            ),
        }

    if category == "outlier":
        return {
            **state,
            "category": "outlier",
            "status": STATUS_NEEDS_CLARIFICATION,
            "question": (
                "I didn't understand your request. "
                "Could you rephrase or let me know what you'd like to do?"
            ),
        }

    # category == "action"
    return {
        **state,
        "category": "action",
        "action_name": parsed.get("action_name", ""),
        "action_args": parsed.get("action_args", {}),
    }
