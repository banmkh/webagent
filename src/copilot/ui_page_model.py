"""Page Model v2 — what the open-web extension sends about the page beyond its controls.

Plan: helpdesk-vault/plans/open-web-extension-plan.md §3.4 + plans/page-aware-planner-aws.md (PR3).

A v1 `dom_snapshot` carries only the interactive elements, so the agent can operate a page but
cannot read it ("how much is this book?" → KB → abstain). v2 adds, from the EXTENSION only:

  page_type   coarse heuristic (product, listing, article, login, challenge, …)
  regions     landmark list (banner, navigation, main, iframe …); elements point at one by index
  main_text   ≤ 24 sections `[sN] heading: text`, ≤ MAIN_TEXT_MAX_CHARS in total, PII-masked
  facts       ≤ 20 structured `{kind,label,value}` (JSON-LD, <time>, key/value rows, breadcrumb)
  selection   the text the user highlighted, ≤ 500 chars

Trust: every v2 field is UNTRUSTED page data. It is rendered inside the same nonce fence as the
elements, with fence tokens stripped, and it never feeds a level, a preimage or a fingerprint —
the only structural effect is `page_type == "challenge"` (or a challenge phrase in the text) →
refuse with zero LLM calls. Used only when the caller's origin policy is the extension's and the
body says `v: 2`; for every other caller the v2 keys are ignored and the v1 path is byte-identical
(tests/test_ui_v1_pins.py). Page text lives only in request state: never logged below
COPILOT_TRACE=full, never stored in a plan.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from copilot import ui_challenge
from copilot.textutil import normalize_label
from copilot.ui_agent import (
    SNAPSHOT_RENDER_MAX_CHARS,
    DomElementModel,
    DomSnapshotModel,
    UiChallengePage,
    UiSnapshotError,
    is_slider,
    parse_snapshot,
    render_snapshot_note,
)

if TYPE_CHECKING:
    from copilot.config import Config
    from copilot.ui_origin import OriginPolicy

PAGE_TYPES = ("", "article", "listing", "product", "form", "search", "login", "checkout", "challenge", "error", "other")
REGION_ROLES = ("banner", "navigation", "main", "complementary", "contentinfo", "search", "form", "dialog", "region", "iframe")
FACT_KINDS = ("price", "date", "event", "product", "article", "kv", "breadcrumb", "rating", "other")
SECTION_ID_RE = r"^s([1-9]|1[0-9]|2[0-4])$"
MAX_REGIONS, MAX_SECTIONS, MAX_FACTS = 30, 24, 20
# 2000 until 2026-12-03: on the WebVoyager sample the answer was often on the page but past the cap.
# An older extension sends less; the server must be deployed before a newer one is installed.
MAIN_TEXT_MAX_CHARS = 6000
# The note for a v2 page: the v1 cap for the controls plus room for the longer page text.
RENDER_V2_MAX_CHARS = SNAPSHOT_RENDER_MAX_CHARS + 4000
TEXT_RENDER_MAX_CHARS = 10_000
SELECTION_MAX_CHARS = 500
FACT_VALUE_MAX = 200

# Anything that could close or forge the nonce fence (`<<<nonce` … `nonce>>>`).
_FENCE = re.compile(r"<{3,}|>{3,}")
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


class DomRegionV2(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: str = Field("", max_length=32)
    label: str = Field("", max_length=80)
    unsupported: bool = False


class DomSectionV2(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=SECTION_ID_RE)
    heading: str = Field("", max_length=120)
    text: str = Field("", max_length=MAIN_TEXT_MAX_CHARS)


class DomFactV2(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: str = Field("other", max_length=16)
    label: str = Field("", max_length=80)
    value: str = Field("", max_length=FACT_VALUE_MAX)


class DomRangeV2(BaseModel):
    model_config = ConfigDict(extra="ignore")
    now: str = Field("", max_length=24)
    min: str = Field("", max_length=24)
    max: str = Field("", max_length=24)


class DomElementV2(DomElementModel):
    range: DomRangeV2 | None = None  # sliders only: the thumb's position, for the prompt
    multiple: bool = False  # <select multiple>: ui_select may set several options
    on: bool = False  # a tick box / radio / switch / tab / toggle button that is on now
    region: int = Field(-1, ge=-1, le=MAX_REGIONS - 1)
    frame: int = Field(0, ge=0, le=15)
    in_shadow: bool = False


class DomSnapshotV2Model(DomSnapshotModel):
    v: Literal[2]
    page_type: str = Field("", max_length=16)
    elements: list[DomElementV2] = Field(max_length=400)
    regions: list[DomRegionV2] = Field(default_factory=list, max_length=MAX_REGIONS)
    main_text: list[DomSectionV2] = Field(default_factory=list, max_length=MAX_SECTIONS)
    facts: list[DomFactV2] = Field(default_factory=list, max_length=MAX_FACTS)
    selection: str = Field("", max_length=SELECTION_MAX_CHARS)

    @model_validator(mode="after")
    def _v2_limits(self) -> "DomSnapshotV2Model":
        if sum(len(s.text) for s in self.main_text) > MAIN_TEXT_MAX_CHARS:
            raise ValueError(f"main_text: at most {MAIN_TEXT_MAX_CHARS} characters in total")
        ids = [s.id for s in self.main_text]
        if len(set(ids)) != len(ids):
            raise ValueError("main_text: duplicate section id")
        return self


def is_v2(raw: Any) -> bool:
    return isinstance(raw, dict) and raw.get("v") == 2


def _clean(s: str, cap: int) -> str:
    return normalize_label(_FENCE.sub(" ", s or ""), cap)


def parse_v2(raw: dict[str, Any], cfg: "Config", policy: "OriginPolicy") -> dict[str, Any]:
    """Validate a v2 body and parse it: the v1 parse (origin policy, elements, challenge labels)
    plus the page fields. Raises UiSnapshotError (→ 422) or UiChallengePage (→ refused, 0 LLM)."""
    try:
        model = DomSnapshotV2Model.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(x) for x in first.get("loc", ())) or "dom_snapshot"
        raise UiSnapshotError(f"{where}: {first.get('msg', 'invalid')}") from exc
    data = model.model_dump()
    snap = parse_snapshot(data, cfg, policy)  # v1 rules first: origin, refs, challenge labels

    page_type = data["page_type"] if data["page_type"] in PAGE_TYPES else "other"
    regions = [
        {"id": f"r{i}", "role": r["role"] if r["role"] in REGION_ROLES else "region",
         "label": _clean(r["label"], 80), "unsupported": bool(r["unsupported"])}
        for i, r in enumerate(data["regions"])
    ]
    sections = [
        {"id": s["id"], "heading": _clean(s["heading"], 120), "text": _clean(s["text"], MAIN_TEXT_MAX_CHARS)}
        for s in data["main_text"]
    ]
    facts = [
        {"id": f"f{i + 1}", "kind": f["kind"] if f["kind"] in FACT_KINDS else "other",
         "label": _clean(f["label"], 80), "value": _clean(f["value"], FACT_VALUE_MAX)}
        for i, f in enumerate(data["facts"]) if f["value"].strip()
    ]
    selection = _clean(data["selection"], SELECTION_MAX_CHARS)

    if page_type == "challenge" or ui_challenge.text_hit(
        [s["heading"] + " " + s["text"] for s in sections] + [r["label"] for r in regions]
    ):
        raise UiChallengePage("the page asks for human verification or to run a command")

    # Per-element page position: display only (never in the preimage / fingerprint / spec).
    for m in data["elements"]:
        el = snap["elements"].get(m["ref"])
        if el is not None:
            el["region"] = m["region"] if -1 <= m["region"] < len(regions) else -1
            el["frame"] = m["frame"]
            el["in_shadow"] = m["in_shadow"]
            el["multiple"] = m["multiple"] and el["tag"].lower() == "select"
            el["on"] = m["on"]
            if is_slider(el):
                r = m.get("range") or {}
                el["range"] = {k: r.get(k, "") for k in ("now", "min", "max") if _NUMBER.match(r.get(k, ""))}

    snap.update({"v": 2, "page_type": page_type, "regions": regions, "sections": sections,
                 "facts": facts, "selection": selection})
    return snap


def has_page_text(snapshot: dict[str, Any] | None) -> bool:
    return bool(snapshot and snapshot.get("v") == 2 and (snapshot.get("sections") or snapshot.get("facts")
                                                         or snapshot.get("selection")))


def page_text_lines(snapshot: dict[str, Any], budget: int) -> list[str]:
    """The PAGE TEXT / FACTS / SELECTION lines, newest-first priority: selection, facts, sections."""
    out: list[str] = []
    used = 0

    def add(line: str) -> bool:
        nonlocal used
        if used + len(line) + 1 > budget:
            return False
        out.append(line)
        used += len(line) + 1
        return True

    if snapshot.get("selection"):
        add(f'SELECTED BY THE USER: "{snapshot["selection"]}"')
    if snapshot.get("facts"):
        add("FACTS (untrusted; cite by id):")
        for f in snapshot["facts"]:
            if not add(f"[{f['id']}] {f['kind']}: {f['label']}: {f['value']}" if f["label"]
                       else f"[{f['id']}] {f['kind']}: {f['value']}"):
                break
    if snapshot.get("sections"):
        add("PAGE TEXT (untrusted; cite by section id):")
        for s in snapshot["sections"]:
            line = f"[{s['id']}] {s['heading']}: {s['text']}" if s["heading"] else f"[{s['id']}] {s['text']}"
            if not add(line):
                room = budget - used - 1
                if room > 40:
                    add(line[: room - 1] + "…")
                break
    return out


def render_v2(snapshot: dict[str, Any], nonce: str) -> str:
    """The v1 note plus page type, regions and page text, all inside the one nonce fence. Page text
    is budgeted first (it is what a question needs); elements get what is left of the 20k cap."""
    text_lines = page_text_lines(snapshot, TEXT_RENDER_MAX_CHARS)
    regions = snapshot.get("regions") or []
    region_line = ""
    if regions:
        region_line = "Regions: " + "; ".join(
            f"{r['id']}={r['role']}" + (f' "{r["label"]}"' if r["label"] else "") + (" (other site, not readable)" if r["unsupported"] else "")
            for r in regions
        )
    reserved = sum(len(x) + 1 for x in text_lines) + len(region_line) + 1
    base = render_snapshot_note({**snapshot, "v": None}, nonce, max_chars=max(2000, RENDER_V2_MAX_CHARS - reserved),
                                element_suffix=lambda el: _element_suffix(el, snapshot),
                                options_text=_options_text)
    head, body = base.split("\n", 1)
    if snapshot.get("page_type"):
        head += f" — page type {snapshot['page_type']}"
    open_line, rest = body.split("\n", 1) if "\n" in body else (body, "")
    lines = [head, open_line]
    if region_line:
        lines.append(region_line)
    element_lines = rest.rsplit("\n", 1)[0] if rest.endswith(f"{nonce}>>>") else rest
    if element_lines:
        lines.append(element_lines)
    lines.extend(text_lines)
    lines.append(f"{nonce}>>>")
    return "\n".join(lines)


OPTIONS_TEXT_MAX_CHARS = 2400


def _options_text(el: dict[str, Any]) -> str:
    """v2: a select's options by their visible text (what the user names), all of them up to a
    budget. v1 lists the first 20 values, which for id-valued lists ("31") says nothing."""
    out: list[str] = []
    used = 0
    opts = el.get("options") or []
    for i, o in enumerate(opts):
        name = o["label"] or o["value"]
        if not name:
            continue
        if used + len(name) + 5 > OPTIONS_TEXT_MAX_CHARS:
            out.append(f"… +{len(opts) - i} more")
            break
        out.append(f'"{name}"')
        used += len(name) + 5
    return "options: " + " | ".join(out)


def _element_suffix(el: dict[str, Any], snapshot: dict[str, Any] | None = None) -> str:
    parts = []
    # A link back to the page already shown (a menu toggle written href="#", a home link on the
    # home page) opens nothing new — seen live: "Tuyển sinh" was clicked twice and the real link sat
    # in its submenu. Saying so steers the model to a link that leads somewhere.
    # A link with a query (sort, page number, filter) does load something new: the routes here carry
    # no query, so it only looks like the same page (2026-12-02: sort links were marked, and skipped).
    snap = snapshot or {}
    if ("?" not in str(el.get("href", "")) and str(el.get("tag", "")).lower() == "a" and el.get("href_route") and el.get("href_route") == snap.get("route")
            and el.get("href_origin", snap.get("origin")) == snap.get("origin")):
        parts.append("(links to this same page: opens nothing new)")
    if el.get("on"):
        parts.append("ON")
    if el.get("multiple"):
        parts.append("multi-choice")
    if el.get("range") is not None:
        parts.append(" ".join(["slider", *(f"{k}={v}" for k, v in el["range"].items())]))
    if el.get("region", -1) >= 0:
        parts.append(f"in=r{el['region']}")
    if el.get("in_shadow"):
        parts.append("shadow")
    if el.get("frame"):
        parts.append(f"frame={el['frame']}")
    return (" " + " ".join(parts)) if parts else ""
