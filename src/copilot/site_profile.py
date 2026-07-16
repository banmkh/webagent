"""Per-deployment SITE PROFILE — the operator-authored framing that tailors the co-pilot's
classify + answer prompts to the specific website it is embedded on.

Single-tenant: one co-pilot process serves one site. The profile is trusted OPERATOR config
(never host- or client-supplied), loaded once from the environment and cached behind a
lazy-singleton-with-reset — a deliberate structural clone of actions.py's
`catalog()`/`reset_catalog()` and the `COPILOT_ACTIONS_MANIFEST_PATH` loader, so it reads as
idiomatic and a future DB-backed source (Phase 4) can slot in behind `site_profile()` without
touching any prompt-builder call site.

SECURITY: a profile carries FRAMING TEXT ONLY — no action ids, roles, or sensitivity. The prompt
builders render this framing FIRST and the immutable Categories/catalog/JSON-schema/Rules block
LAST, so profile text can never structurally override a security rule (pinned by a builder test).
Every field is still sanitized (control chars stripped, length hard-capped) even though it is
operator-authored, so a careless edit cannot blow the classify token budget or inject control
sequences.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

# Per-field hard caps (chars). Framing is prose; these bound the classify/answer input budget
# on the small model regardless of what an operator pastes in.
_MAX_SHORT = 200        # name, domain, tone
_MAX_LONG = 2000        # description, topic_scope, out_of_scope_handling
_MAX_QUESTION = 300     # each example question
_MAX_QUESTIONS = 10     # number of example questions
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # keep \t \n \r, drop the rest


class SiteProfileError(Exception):
    """Raised when a CONFIGURED site profile is malformed — fail fast, never silently fall back."""


@dataclass(frozen=True)
class SiteProfile:
    """Framing-only description of the embedding site. All fields are plain text."""

    name: str
    description: str
    domain: str = ""
    tone: str = ""
    topic_scope: str = ""
    example_questions: tuple[str, ...] = field(default_factory=tuple)
    out_of_scope_handling: str = ""


# The unconfigured profile: ALL FRAMING FIELDS EMPTY. The prompt builders anchor the fixed
# identities themselves ("a classifier for an AI co-pilot widget embedded on {site}", "a support
# assistant") and fall back to the generic defaults ("a website", no name/tone) when these fields
# are blank — so an unconfigured deployment reproduces today's prompts byte-for-byte and the
# existing suite is unchanged. Pinned by test_site_prompt_parity.
DEFAULT_PROFILE = SiteProfile(
    name="",
    description="",
    domain="",
    tone="",
    topic_scope="",
    example_questions=(),
    out_of_scope_handling="",
)

_ALLOWED_KEYS = {
    "version",
    "name",
    "description",
    "domain",
    "tone",
    "topic_scope",
    "example_questions",
    "out_of_scope_handling",
}


def _clean(value: object, cap: int, field_name: str) -> str:
    """Coerce to str, strip control chars, and hard-cap length. Rejects non-string scalars."""
    if not isinstance(value, str):
        raise SiteProfileError(f"site profile field {field_name!r} must be a string, got {type(value).__name__}")
    return _CONTROL_CHARS.sub("", value).strip()[:cap]


def parse_profile(data: dict) -> SiteProfile:
    """Validate + sanitize a raw profile dict (version 1) into a SiteProfile.

    Mirrors action_manifest.parse_manifest: version-gate, reject unknown top-level keys, and
    coerce/sanitize every field. A CONFIGURED-but-broken profile raises SiteProfileError.
    """
    if not isinstance(data, dict):
        raise SiteProfileError(f"site profile must be a JSON object, got {type(data).__name__}")

    version = data.get("version", 1)
    if version != 1:
        raise SiteProfileError(f"unsupported site profile version: {version!r}")

    unknown = set(data) - _ALLOWED_KEYS
    if unknown:
        raise SiteProfileError(f"unknown site profile keys: {sorted(unknown)}")

    if "name" not in data or "description" not in data:
        raise SiteProfileError("site profile requires 'name' and 'description'")

    raw_questions = data.get("example_questions", [])
    if not isinstance(raw_questions, list):
        raise SiteProfileError("'example_questions' must be a list of strings")
    questions = tuple(
        _clean(q, _MAX_QUESTION, "example_questions[]") for q in raw_questions[:_MAX_QUESTIONS]
    )

    return SiteProfile(
        name=_clean(data["name"], _MAX_SHORT, "name"),
        description=_clean(data["description"], _MAX_LONG, "description"),
        domain=_clean(data.get("domain", ""), _MAX_SHORT, "domain"),
        tone=_clean(data.get("tone", ""), _MAX_SHORT, "tone"),
        topic_scope=_clean(data.get("topic_scope", ""), _MAX_LONG, "topic_scope"),
        example_questions=tuple(q for q in questions if q),
        out_of_scope_handling=_clean(data.get("out_of_scope_handling", ""), _MAX_LONG, "out_of_scope_handling"),
    )


def profile_to_dict(profile: SiteProfile) -> dict:
    """Serialize a SiteProfile to a JSON-safe dict (version 1) — the inverse of parse_profile,
    used to persist a profile in the DB (Phase 4)."""
    return {
        "version": 1,
        "name": profile.name,
        "description": profile.description,
        "domain": profile.domain,
        "tone": profile.tone,
        "topic_scope": profile.topic_scope,
        "example_questions": list(profile.example_questions),
        "out_of_scope_handling": profile.out_of_scope_handling,
    }


def load_profile() -> SiteProfile | None:
    """Load the profile from the environment, or None if unconfigured.

    `COPILOT_SITE_PROFILE_PATH` (a file path) wins; else `COPILOT_SITE_PROFILE` is parsed as
    inline JSON. A configured-but-broken profile raises SiteProfileError (fail fast). Structural
    clone of action_manifest.load_manifest_actions.
    """
    path = os.environ.get("COPILOT_SITE_PROFILE_PATH", "").strip()
    inline = os.environ.get("COPILOT_SITE_PROFILE", "").strip()
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise SiteProfileError(f"could not load site profile at {path!r}: {exc}") from exc
        return parse_profile(data)
    if inline:
        try:
            data = json.loads(inline)
        except json.JSONDecodeError as exc:
            raise SiteProfileError(f"COPILOT_SITE_PROFILE is not valid JSON: {exc}") from exc
        return parse_profile(data)
    return None


_PROFILE_CACHE: SiteProfile | None = None
# The DB-activated profile (Phase 4), warmed into memory at startup / on activation by the
# profile store. site_profile() stays SYNC for the nodes; the async DB read happens only in the
# lifespan and the activate endpoint, which push the result here via set_db_active_profile().
_DB_ACTIVE: SiteProfile | None = None


def set_db_active_profile(profile: SiteProfile | None) -> None:
    """Set (or clear) the DB-activated profile and drop the cache so the next read rebuilds.
    Called after loading the active row at startup and after an admin activation."""
    global _DB_ACTIVE
    _DB_ACTIVE = profile
    reset_profile()


def _build_profile() -> SiteProfile:
    """Precedence: an explicit env/file profile (operator override) wins; else the DB-activated
    profile (self-serve draft→review→activate); else the byte-for-byte back-compat default."""
    return load_profile() or _DB_ACTIVE or DEFAULT_PROFILE


def _get_profile() -> SiteProfile:
    global _PROFILE_CACHE
    if _PROFILE_CACHE is None:
        _PROFILE_CACHE = _build_profile()
    return _PROFILE_CACHE


def reset_profile() -> None:
    """Drop the cached profile so the next access reloads (profile reload / tests)."""
    global _PROFILE_CACHE
    _PROFILE_CACHE = None


def site_profile() -> SiteProfile:
    """Return the active site profile (env-configured, or the default framing)."""
    return _get_profile()
