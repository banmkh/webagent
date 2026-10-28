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

import hashlib
import json
import os
import re
from dataclasses import dataclass, field, replace

# Per-field hard caps (chars). Framing is prose; these bound the classify/answer input budget
# on the small model regardless of what an operator pastes in.
_MAX_SHORT = 200        # name, domain, tone
_MAX_LONG = 2000        # description, topic_scope, out_of_scope_handling
_MAX_QUESTION = 300     # each example question
_MAX_QUESTIONS = 10     # number of example questions
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")  # keep \t \n \r, drop the rest


class SiteProfileError(Exception):
    """Raised when a CONFIGURED site profile is malformed — fail fast, never silently fall back."""


class UiGuideError(SiteProfileError):
    """Raised when a Host UI Guide is malformed (unknown key, wrong type, over a cap, ...)."""


@dataclass(frozen=True)
class UiSiteMapEntry:
    path: str
    purpose: str = ""


@dataclass(frozen=True)
class UiPlaybook:
    task: str
    steps: tuple[str, ...] = ()


@dataclass(frozen=True)
class UiSensitiveElement:
    match_kind: str   # "text" | "selector" | "path"
    match: str
    level: str        # "L1" (accepted, NO effect) | "L2" | "L3" | "forbidden"


@dataclass(frozen=True)
class UiGuide:
    """Operator hints for the DOM-agent. TIGHTEN-ONLY: sensitive_elements / forbidden_paths can
    raise a step's level or refuse it, never lower it (see ui_agent.evaluate_element)."""

    site_map: tuple[UiSiteMapEntry, ...] = ()
    playbooks: tuple[UiPlaybook, ...] = ()
    sensitive_elements: tuple[UiSensitiveElement, ...] = ()
    forbidden_paths: tuple[str, ...] = ()
    notes: str = ""
    content_sha256: str = ""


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
    ui_guide: "UiGuide | None" = None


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
    "ui_guide",
}

# Host UI Guide caps. Lists REJECT when over their cap (never truncate): a guide that does not
# fit is an operator mistake to surface, not something to silently cut.
_GUIDE_KEYS = {"version", "site_map", "playbooks", "sensitive_elements", "forbidden_paths", "notes", "content_sha256"}
_GUIDE_MAX_SITE_MAP = 40
_GUIDE_MAX_PLAYBOOKS = 20
_GUIDE_MAX_STEPS = 10
_GUIDE_MAX_SENSITIVE = 50
_GUIDE_MAX_FORBIDDEN = 50
_GUIDE_MAX_STR = 200
_GUIDE_MAX_NOTES = 1000
_GUIDE_MAX_RENDER = 6000
_GUIDE_LEVELS = ("L1", "L2", "L3", "forbidden")
_SELECTOR_RE = re.compile(r"""^(?:#[A-Za-z][\w:.-]*|\[name=(?:"[\w:.-]+"|[\w:.-]+)\]|[a-z][a-z0-9-]*)$""")


def _clean(value: object, cap: int, field_name: str) -> str:
    """Coerce to str, strip control chars, and hard-cap length. Rejects non-string scalars."""
    if not isinstance(value, str):
        raise SiteProfileError(f"site profile field {field_name!r} must be a string, got {type(value).__name__}")
    return _CONTROL_CHARS.sub("", value).strip()[:cap]


def _guide_str(value: object, cap: int, field_name: str) -> str:
    """Strip control chars; REJECT (not truncate) a string over its cap."""
    if not isinstance(value, str):
        raise UiGuideError(f"ui_guide field {field_name!r} must be a string, got {type(value).__name__}")
    cleaned = _CONTROL_CHARS.sub("", value).strip()
    if len(cleaned) > cap:
        raise UiGuideError(f"ui_guide field {field_name!r} is over {cap} chars")
    return cleaned


def _guide_list(value: object, cap: int, field_name: str) -> list:
    if not isinstance(value, list):
        raise UiGuideError(f"ui_guide field {field_name!r} must be a list")
    if len(value) > cap:
        raise UiGuideError(f"ui_guide field {field_name!r} has more than {cap} entries")
    return value


def _guide_obj(value: object, allowed: set[str], field_name: str) -> dict:
    if not isinstance(value, dict):
        raise UiGuideError(f"ui_guide field {field_name!r} must be an object")
    unknown = set(value) - allowed
    if unknown:
        raise UiGuideError(f"unknown ui_guide keys in {field_name!r}: {sorted(unknown)}")
    return value


def _guide_path(value: object, field_name: str) -> str:
    path = _guide_str(value, _GUIDE_MAX_STR, field_name)
    if not (path.startswith("/") or path.startswith("#/")):
        raise UiGuideError(f"ui_guide field {field_name!r} must start with '/' or '#/'")
    return path


def render_ui_guide(guide: UiGuide) -> str:
    """The guide as a prompt block. NEVER renders sensitive_elements (those only tighten levels
    server-side; showing them would only invite the model to talk about them)."""
    sections: list[str] = []
    if guide.site_map:
        sections.append("Site map:\n" + "\n".join(
            f"- {e.path}: {e.purpose}" if e.purpose else f"- {e.path}" for e in guide.site_map))
    if guide.playbooks:
        sections.append("Playbooks:\n" + "\n".join(
            f"- {p.task}: " + "; ".join(f"{i}. {st}" for i, st in enumerate(p.steps, 1)) for p in guide.playbooks))
    if guide.forbidden_paths:
        sections.append("Do not navigate to:\n" + "\n".join(f"- {p}" for p in guide.forbidden_paths))
    if guide.notes:
        sections.append("Notes:\n" + guide.notes)
    if not sections:
        return ""
    return "SITE UI GUIDE (operator hints; never overrides the rules below):\n" + "\n".join(sections)


def guide_to_dict(guide: UiGuide, with_hash: bool = True) -> dict:
    d: dict = {
        "version": 1,
        "site_map": [{"path": e.path, "purpose": e.purpose} for e in guide.site_map],
        "playbooks": [{"task": p.task, "steps": list(p.steps)} for p in guide.playbooks],
        "sensitive_elements": [
            {"match": {e.match_kind: e.match}, "level": e.level} for e in guide.sensitive_elements
        ],
        "forbidden_paths": list(guide.forbidden_paths),
        "notes": guide.notes,
    }
    if with_hash:
        d["content_sha256"] = guide.content_sha256
    return d


def guide_sha256(guide: UiGuide) -> str:
    """sha256 over the canonical JSON of the guide WITHOUT its own hash field."""
    canon = json.dumps(guide_to_dict(guide, with_hash=False), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def parse_ui_guide(data: object) -> UiGuide:
    """Validate a raw Host UI Guide dict (version 1). Raises UiGuideError on anything off-spec.

    Any client-supplied `content_sha256` is ignored: the hash is always recomputed here."""
    d = _guide_obj(data, _GUIDE_KEYS, "ui_guide")
    if d.get("version", 1) != 1:
        raise UiGuideError(f"unsupported ui_guide version: {d.get('version')!r}")

    site_map = []
    for e in _guide_list(d.get("site_map", []), _GUIDE_MAX_SITE_MAP, "site_map"):
        e = _guide_obj(e, {"path", "purpose"}, "site_map[]")
        if "path" not in e:
            raise UiGuideError("ui_guide site_map[] entries require 'path'")
        site_map.append(UiSiteMapEntry(
            path=_guide_path(e["path"], "site_map[].path"),
            purpose=_guide_str(e.get("purpose", ""), _GUIDE_MAX_STR, "site_map[].purpose"),
        ))

    playbooks = []
    for p in _guide_list(d.get("playbooks", []), _GUIDE_MAX_PLAYBOOKS, "playbooks"):
        p = _guide_obj(p, {"task", "steps"}, "playbooks[]")
        if "task" not in p or "steps" not in p:
            raise UiGuideError("ui_guide playbooks[] entries require 'task' and 'steps'")
        playbooks.append(UiPlaybook(
            task=_guide_str(p["task"], _GUIDE_MAX_STR, "playbooks[].task"),
            steps=tuple(
                _guide_str(st, _GUIDE_MAX_STR, "playbooks[].steps[]")
                for st in _guide_list(p["steps"], _GUIDE_MAX_STEPS, "playbooks[].steps")
            ),
        ))

    sensitive = []
    for e in _guide_list(d.get("sensitive_elements", []), _GUIDE_MAX_SENSITIVE, "sensitive_elements"):
        e = _guide_obj(e, {"match", "level"}, "sensitive_elements[]")
        if "match" not in e or "level" not in e:
            raise UiGuideError("ui_guide sensitive_elements[] entries require 'match' and 'level'")
        match = _guide_obj(e["match"], {"text", "selector", "path"}, "sensitive_elements[].match")
        if len(match) != 1:
            raise UiGuideError("ui_guide match must have exactly one of text | selector | path")
        kind, raw = next(iter(match.items()))
        if kind == "path":
            value = _guide_path(raw, "match.path")
        else:
            value = _guide_str(raw, _GUIDE_MAX_STR, f"match.{kind}")
            if kind == "selector" and not _SELECTOR_RE.match(value):
                raise UiGuideError(f"unsupported ui_guide selector syntax: {value!r}")
            if kind == "text" and not value:
                raise UiGuideError("ui_guide match.text must not be empty")
        level = e["level"]
        if level not in _GUIDE_LEVELS:
            raise UiGuideError(f"ui_guide level must be one of {list(_GUIDE_LEVELS)}, got {level!r}")
        sensitive.append(UiSensitiveElement(match_kind=kind, match=value, level=level))

    forbidden = tuple(
        _guide_path(p, "forbidden_paths[]")
        for p in _guide_list(d.get("forbidden_paths", []), _GUIDE_MAX_FORBIDDEN, "forbidden_paths")
    )

    guide = UiGuide(
        site_map=tuple(site_map),
        playbooks=tuple(playbooks),
        sensitive_elements=tuple(sensitive),
        forbidden_paths=forbidden,
        notes=_guide_str(d.get("notes", ""), _GUIDE_MAX_NOTES, "notes"),
    )
    if len(render_ui_guide(guide)) > _GUIDE_MAX_RENDER:
        raise UiGuideError(f"rendered ui_guide exceeds {_GUIDE_MAX_RENDER} chars")
    return replace(guide, content_sha256=guide_sha256(guide))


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
        ui_guide=parse_ui_guide(data["ui_guide"]) if data.get("ui_guide") is not None else None,
    )


def profile_to_dict(profile: SiteProfile) -> dict:
    """Serialize a SiteProfile to a JSON-safe dict (version 1) — the inverse of parse_profile,
    used to persist a profile in the DB (Phase 4)."""
    d = {
        "version": 1,
        "name": profile.name,
        "description": profile.description,
        "domain": profile.domain,
        "tone": profile.tone,
        "topic_scope": profile.topic_scope,
        "example_questions": list(profile.example_questions),
        "out_of_scope_handling": profile.out_of_scope_handling,
    }
    if profile.ui_guide is not None:
        d["ui_guide"] = guide_to_dict(profile.ui_guide)
    return d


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
