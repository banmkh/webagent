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


def extract_title(html: str, fallback: str) -> str:
    m = _TITLE_RE.search(html)
    if not m:
        return fallback
    title = re.sub(r"\s+", " ", m.group(1)).strip()
    return title or fallback


def html_to_text(html: str) -> str:
    """Convert HTML to markdown-ish text (headings preserved for the chunker)."""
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


def content_hash(text: str) -> str:
    """Stable SHA-256 of the extracted text (drives upsert-by-hash skip logic)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
