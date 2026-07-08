"""HTML → markdown-ish text + title + content hash.

`html2text` (optional `[crawl]` extra) converts HTML to markdown so `<h2>` becomes
`## ` and the existing heading-based `chunk_markdown` splits pages naturally. The
`<title>` is pulled straight from the raw HTML. `content_hash` over the extracted
text drives upsert-by-hash: unchanged pages skip re-embedding.
"""

from __future__ import annotations

import hashlib
import re

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)

# Main-content extraction: prefer the semantic content container so nav/header/
# footer chrome never reaches the chunker. Heuristic (regex, no parser dep): the
# FIRST <main>/<article>, or the first element carrying role="main". Nested same-
# tag content would truncate at the inner close tag — acceptable for a v1 gate
# whose only job is to narrow, never to re-admit.
_MAIN_RE = re.compile(r"<(main|article)\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
_ROLE_MAIN_RE = re.compile(
    r"""<(\w+)\b[^>]*\brole\s*=\s*["']main["'][^>]*>(.*?)</\1>""",
    re.IGNORECASE | re.DOTALL,
)
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_ANCHOR_RE = re.compile(r"<a\b[^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")

# Quality-gate thresholds (module constants so they are visible + tunable):
#   thin content — a page whose extracted text is shorter than this is almost
#   always a redirect stub, empty template, or error page, not knowledge.
MIN_CONTENT_CHARS = 200
#   navigation shell — when most of the visible text sits inside <a> tags the
#   page is a nav/index/listing, not prose. 0.6 keeps genuine articles (which
#   carry some inline links) while dropping link-farm menus.
MAX_ANCHOR_RATIO = 0.6


def extract_title(html: str, fallback: str) -> str:
    m = _TITLE_RE.search(html)
    if not m:
        return fallback
    title = re.sub(r"\s+", " ", m.group(1)).strip()
    return title or fallback


def _visible_text(html: str) -> str:
    """Collapse HTML to its visible text (scripts/styles removed, tags stripped)."""
    without_code = _SCRIPT_STYLE_RE.sub(" ", html)
    stripped = _TAG_RE.sub(" ", without_code)
    return re.sub(r"\s+", " ", stripped).strip()


def extract_main_html(html: str) -> str | None:
    """Return the inner HTML of the page's main-content container, or None."""
    m = _MAIN_RE.search(html) or _ROLE_MAIN_RE.search(html)
    return m.group(2) if m else None


def html_to_text(html: str, main_only: bool = True) -> str:
    """Convert HTML to markdown-ish text (headings preserved for the chunker).

    When `main_only` and a <main>/<article>/role="main" container exists, only its
    content is converted so site chrome (nav, header, footer) is dropped up front;
    otherwise the whole document is converted (unchanged legacy behavior).
    """
    if main_only:
        main = extract_main_html(html)
        if main is not None:
            html = main
    try:
        import html2text  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise RuntimeError(
            "html2text is not installed. Install the optional 'crawl' extra to use "
            "the crawler: pip install 'copilot[crawl]'"
        ) from exc
    h = html2text.HTML2Text()
    h.ignore_links = True
    h.ignore_images = True
    h.body_width = 0  # don't hard-wrap; keep paragraphs intact
    return h.handle(html).strip()


def anchor_text_ratio(html: str) -> float:
    """Fraction of visible text that lives inside <a> tags (0.0 when no text)."""
    total = len(_visible_text(html))
    if total == 0:
        return 0.0
    anchor = sum(len(_visible_text(a)) for a in _ANCHOR_RE.findall(html))
    return anchor / total


def passes_quality_gate(html: str, text: str) -> tuple[bool, str]:
    """Post-fetch content gate. Returns (keep, reason); reason is set only on drop.

    Drops navigation shells and empty templates: extracted text under
    MIN_CONTENT_CHARS, or an anchor-text ratio above MAX_ANCHOR_RATIO. Only ever
    narrows the crawl; a page it keeps still faces the knowledge gate + hash check.
    """
    if len(text.strip()) < MIN_CONTENT_CHARS:
        return False, f"thin content ({len(text.strip())} chars)"
    ratio = anchor_text_ratio(html)
    if ratio > MAX_ANCHOR_RATIO:
        return False, f"navigation shell (link ratio {ratio:.2f})"
    return True, ""


def content_hash(text: str) -> str:
    """Stable SHA-256 of the extracted text (drives upsert-by-hash skip logic)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
