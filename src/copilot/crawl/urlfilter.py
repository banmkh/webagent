"""Crawl-scope filtering: exclude/include path globs + ID-template collapsing.

Deterministic Layer-1 noise control for discovery (no LLM involved):

  1. `exclude_paths` globs drop known-junk paths ("/cart*", "/search*").
  2. `include_paths` globs, when non-empty, restrict the crawl to curated areas
     ("/docs/*", "/faq*"). Exclude wins over include.
  3. Template collapsing: URLs whose path differs only by an ID-like segment
     ("/game/0d04...", "/game/ff67...") share the template "/game/{id}". After
     `max_per_template` pages of one template, the rest are skipped — a
     high-cardinality catalog can't eat the page budget that curated docs need.

`UrlFilter` is stateful (template counting requires it) and records every skip
with a reason, so the crawl response and dashboard can show what was dropped and
why — no silent truncation. It only ever NARROWS the discovered, same-domain,
SSRF-checked candidate list; nothing here can add a fetch target.
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from urllib.parse import urlsplit

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)
_HEX_RE = re.compile(r"^[0-9a-f]{16,}$", re.IGNORECASE)

# Paths that are almost never knowledge content: transactional / auth / per-user /
# search surfaces. Merged into every crawl's excludes unless a request opts out
# (use_default_scopes=False). Conservative — when in doubt, a path is left off this
# list rather than risk dropping real documentation.
DEFAULT_EXCLUDE_PATHS: tuple[str, ...] = (
    "/cart*",
    "/checkout*",
    "/basket*",
    "/login*",
    "/logout*",
    "/signin*",
    "/signup*",
    "/register*",
    "/account*",
    "/search*",
    "/wishlist*",
    "/session*",
)


def is_id_segment(segment: str) -> bool:
    """True for path segments that look like record identifiers, not content names.

    Catches UUIDs, all-digit ids, long hex tokens, and long digit-bearing opaque
    tokens (e.g. "B0C3H2K9L1"). False positives on a lone page are harmless:
    collapsing only kicks in when MANY urls share the resulting template.
    """
    if not segment:
        return False
    if segment.isdigit():
        return True
    if _UUID_RE.match(segment) or _HEX_RE.match(segment):
        return True
    # Opaque token: long and digit-dense. The ratio keeps real content slugs that
    # merely contain a number ("top-10-games", "guide-2024.html") out of it.
    return len(segment) >= 8 and sum(c.isdigit() for c in segment) / len(segment) >= 0.3


def template_of(url: str) -> str:
    """Path template with ID-like segments replaced by {id} (query dropped)."""
    path = urlsplit(url).path or "/"
    parts = [("{id}" if is_id_segment(p) else p) for p in path.split("/")]
    return "/".join(parts)


class UrlFilter:
    """Stateful allow/skip decider for one crawl. Records skips with reasons."""

    def __init__(
        self,
        include_paths: tuple[str, ...] = (),
        exclude_paths: tuple[str, ...] = (),
        max_per_template: int = 3,
        use_default_scopes: bool = True,
    ) -> None:
        self._include = tuple(include_paths)
        self._exclude = tuple(exclude_paths)
        # Default lexicon kept separate from user excludes so its drops get their
        # own "default scope" reason (distinct from an explicit "excluded by scope").
        self._default_exclude = DEFAULT_EXCLUDE_PATHS if use_default_scopes else ()
        self._max_per_template = max(1, max_per_template)
        self._template_counts: dict[str, int] = {}
        self.skipped: list[tuple[str, str]] = []  # (url, reason)

    def allow(self, url: str) -> bool:
        path = urlsplit(url).path or "/"
        if any(fnmatchcase(path, pat) for pat in self._default_exclude):
            self.skipped.append((url, "default scope"))
            return False
        if any(fnmatchcase(path, pat) for pat in self._exclude):
            self.skipped.append((url, "excluded by scope"))
            return False
        if self._include and not any(fnmatchcase(path, pat) for pat in self._include):
            self.skipped.append((url, "outside include scope"))
            return False
        template = template_of(url)
        if template != path:  # only cap templates that actually contain an {id}
            n = self._template_counts.get(template, 0)
            if n >= self._max_per_template:
                self.skipped.append((url, f"template {template} over cap"))
                return False
            self._template_counts[template] = n + 1
        return True

    def skip_summary(self, limit: int = 20) -> list[str]:
        """Human-readable skip lines for the crawl response / run record."""
        lines = [f"{url}: {reason}" for url, reason in self.skipped[:limit]]
        if len(self.skipped) > limit:
            lines.append(f"... (+{len(self.skipped) - limit} more filtered)")
        return lines
