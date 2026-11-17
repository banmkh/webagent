"""Deterministic markdown chunking: one chunk per `##` heading section.

No sliding token window — heading-based splits keep chunk boundaries (and
therefore retrieval top-K ordering) reproducible across runs. A section larger
than MAX_CHUNK_CHARS is split further on paragraph boundaries so a heading-less
page can't become one oversized chunk (which dilutes retrieval precision).
"""

import re
import unicodedata
from dataclasses import dataclass, replace

# A section over this size is split on blank-line paragraph boundaries. ~2.5 KB
# keeps a chunk within a couple hundred tokens — small enough for precise
# retrieval, large enough that normal heading sections stay whole.
MAX_CHUNK_CHARS = 2500
# A trailing split piece smaller than this is merged back into the previous
# piece: a 40-char dangling paragraph is not a useful standalone chunk.
MIN_TAIL_CHARS = 200


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    source: str
    title: str
    url: str = ""  # Absolute page URL for crawled/ingested content; "" for the local file corpus
    doc_title: str = ""  # The page's `#` title; lets a bare "## Price" section say WHICH product


def display_title(chunk: Chunk) -> str:
    """"Page — Section" (or just the section when it IS the page title)."""
    if chunk.doc_title and chunk.doc_title != chunk.title:
        return f"{chunk.doc_title} — {chunk.title}"
    return chunk.title


def contextual_text(chunk: Chunk) -> str:
    """The text that is embedded and shown to the generator: page title + section + body.

    Sections are often a bare question or label ("Thông tin sản phẩm") repeated across pages;
    without the page title two products' sections embed almost identically (rag bench
    2026-11-18: adding this header lifted Hit@4 on every model tested).
    """
    head = display_title(chunk)
    return f"{head}\n{chunk.text}" if head else chunk.text


def with_doc_title(chunks: list[Chunk], title: str) -> list[Chunk]:
    """Fill doc_title from the page's <title> for crawled/ingested text that has no `#` heading."""
    title = title.strip()
    return [c if c.doc_title or not title else replace(c, doc_title=title) for c in chunks]


def fold_diacritics(text: str) -> str:
    """Strip Vietnamese (and other Latin) diacritics: "Đổi trả" -> "Doi tra"."""
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def _slugify(heading: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", fold_diacritics(heading.strip()).lower()).strip("-")
    return slug or "section"


def _wrap_oversized(text: str) -> list[str]:
    """Split a single over-cap paragraph (no blank-line break) into <=cap pieces.

    Packs on whitespace boundaries; a pathological single token longer than the cap
    is hard-sliced so the <=cap guarantee holds unconditionally.
    """
    pieces: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if current and len(candidate) > MAX_CHUNK_CHARS:
            pieces.append(current)
            current = word
        else:
            current = candidate
        while len(current) > MAX_CHUNK_CHARS:  # single word longer than the cap
            pieces.append(current[:MAX_CHUNK_CHARS])
            current = current[MAX_CHUNK_CHARS:]
    if current:
        pieces.append(current)
    return pieces


def _split_body(body: str) -> list[str]:
    """Split an oversized section into <=MAX_CHUNK_CHARS pieces on blank lines.

    A body at/under the cap is returned unchanged (`[body]`) so normal sections
    keep their exact single-chunk identity. Paragraphs (blank-line separated) are
    packed greedily; a paragraph that alone exceeds the cap is first sub-split on
    whitespace (`_wrap_oversized`) so no single piece blows the cap. A final piece
    under MIN_TAIL_CHARS is merged into the one before it so splitting never leaves
    a tiny dangling tail chunk (that merge may nudge one piece just over the cap —
    an intentional trade to avoid a useless sub-200-char chunk).
    """
    if len(body) <= MAX_CHUNK_CHARS:
        return [body]
    units: list[str] = []
    for para in re.split(r"\n\s*\n", body):
        if not para.strip():
            continue
        units.extend([para] if len(para) <= MAX_CHUNK_CHARS else _wrap_oversized(para))
    pieces: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if current and len(candidate) > MAX_CHUNK_CHARS:
            pieces.append(current)
            current = unit
        else:
            current = candidate
    if current:
        pieces.append(current)
    if len(pieces) >= 2 and len(pieces[-1]) < MIN_TAIL_CHARS:
        tail = pieces.pop()
        pieces[-1] = f"{pieces[-1]}\n\n{tail}"
    return pieces or [body]


def chunk_markdown(text: str, source: str) -> list[Chunk]:
    """Split markdown into one Chunk per `##` heading section.

    Content before the first `##` heading becomes an intro chunk, titled from
    a leading `#` heading if present, else the source filename. Chunk id =
    f"{source}#{heading_slug}"; order = position within the file.
    """
    lines = text.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_title = ""
    current_lines: list[str] = []

    for line in lines:
        m = re.match(r"^##\s+(.*)", line)
        if m:
            sections.append((current_title, current_lines))
            current_title = m.group(1).strip()
            current_lines = []
        else:
            current_lines.append(line)
    sections.append((current_title, current_lines))

    h1 = re.search(r"^#\s+(.*)", text, re.MULTILINE)
    doc_title = h1.group(1).strip() if h1 else ""

    chunks: list[Chunk] = []
    seen_ids: dict[str, int] = {}
    for title, body_lines in sections:
        body = "\n".join(body_lines).strip()
        if not body:
            continue
        if not title and re.fullmatch(r"#\s+.*", body):
            # A preamble holding only the page's `#` title carries no content of its own (the
            # title already travels on every chunk as doc_title) and would only compete for
            # top-K slots: 35 of 139 chunks in the Vietnamese partner corpus were such stubs.
            continue
        if title:
            chunk_title = title
        else:
            h1 = re.search(r"^#\s+(.*)", body, re.MULTILINE)
            chunk_title = h1.group(1).strip() if h1 else source.rsplit("/", 1)[-1]
        base_id = f"{source}#{_slugify(chunk_title)}"
        for piece in _split_body(body):
            # Disambiguate repeated headings AND split pieces within a file so
            # Chunk.id stays unique (a long section yields base, base-2, base-3…).
            count = seen_ids.get(base_id, 0)
            seen_ids[base_id] = count + 1
            chunk_id = base_id if count == 0 else f"{base_id}-{count + 1}"
            chunks.append(Chunk(id=chunk_id, text=piece, source=source, title=chunk_title, doc_title=doc_title))

    return chunks
