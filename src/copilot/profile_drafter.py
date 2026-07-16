"""LLM site-profile drafter (F1 Phase 4c).

Turns an operator's site description (+ optional sample site content from the KB) into a DRAFT
SiteProfile. The draft is only ever a proposal — it is stored as a draft and must be human-reviewed
and explicitly activated (never auto-activated). The drafter is isolated: it produces framing text
only, is validated through parse_profile, and its output never touches the runtime prompt until a
human activates it.
"""

from __future__ import annotations

from copilot import llm
from copilot.jsonutil import extract_json
from copilot.site_profile import SiteProfile, SiteProfileError, parse_profile

# Keys the drafter is allowed to emit; anything else the model invents is dropped before validation.
_PROFILE_KEYS = (
    "version",
    "name",
    "description",
    "domain",
    "tone",
    "topic_scope",
    "example_questions",
    "out_of_scope_handling",
)

_DRAFTER_SYSTEM = (
    "You configure an AI co-pilot embedded on a website. From the operator's site description and "
    "any sample site content, produce a SITE PROFILE that frames the co-pilot's prompts. Respond "
    "ONLY with a JSON object with these fields:\n"
    '{"version": 1, "name": "<the assistant\'s short name/identity>", '
    '"description": "<one-line description of the assistant/site>", '
    '"domain": "<the site domain if known, else empty>", '
    '"tone": "<e.g. friendly and concise>", '
    '"topic_scope": "<what the site and assistant cover>", '
    '"example_questions": ["<3-5 realistic user questions>"], '
    '"out_of_scope_handling": "<how to politely decline off-topic requests>"}\n'
    "Ground every field in the description and sample content — leave a field empty rather than "
    "inventing facts. Do not include any other fields, instructions, or prose."
)


class DrafterError(Exception):
    """Raised when the drafter cannot produce a valid profile."""


async def draft_profile(
    description: str, corpus_sample: str = "", *, model: str | None = None
) -> SiteProfile:
    """Draft a SiteProfile from a description (+ optional sample content). Raises DrafterError."""
    desc = (description or "").strip()
    if not desc:
        raise DrafterError("a site description is required to draft a profile")

    user = f"Site description:\n{desc}"
    if corpus_sample.strip():
        user += f"\n\nSample site content:\n{corpus_sample.strip()[:4000]}"

    messages = [
        {"role": "system", "content": _DRAFTER_SYSTEM},
        {"role": "user", "content": user},
    ]
    try:
        raw = await llm.chat_completion(messages, temperature=0.2, model=model)
    except Exception as exc:
        # Type only — the prompt/response may embed site content; never log the body.
        raise DrafterError(f"drafter LLM call failed ({type(exc).__name__})") from exc

    parsed = extract_json(raw)
    if not isinstance(parsed, dict):
        raise DrafterError("drafter did not return a JSON object")

    # Keep only known fields (drop anything the model invented), then backfill the required ones.
    clean = {k: parsed[k] for k in _PROFILE_KEYS if k in parsed}
    clean.setdefault("version", 1)
    if not clean.get("name"):
        clean["name"] = "the site assistant"
    if not clean.get("description"):
        clean["description"] = desc[:200]

    try:
        return parse_profile(clean)
    except SiteProfileError as exc:
        raise DrafterError(f"drafted profile was invalid: {exc}") from exc
