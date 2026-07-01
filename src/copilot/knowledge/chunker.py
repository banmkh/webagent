"""Deterministic markdown chunking: one chunk per `##` heading section.

No sliding token window — heading-based splits keep chunk boundaries (and
therefore retrieval top-K ordering) reproducible across runs.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    source: str
    title: str


def _slugify(heading: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", heading.strip().lower()).strip("-")
    return slug or "section"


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

    chunks: list[Chunk] = []
    seen_ids: dict[str, int] = {}
    for title, body_lines in sections:
        body = "\n".join(body_lines).strip()
        if not body:
            continue
        if title:
            chunk_title = title
        else:
            h1 = re.search(r"^#\s+(.*)", body, re.MULTILINE)
            chunk_title = h1.group(1).strip() if h1 else source.rsplit("/", 1)[-1]
        base_id = f"{source}#{_slugify(chunk_title)}"
        # Disambiguate repeated headings within a file so Chunk.id stays unique.
        count = seen_ids.get(base_id, 0)
        seen_ids[base_id] = count + 1
        chunk_id = base_id if count == 0 else f"{base_id}-{count + 1}"
        chunks.append(Chunk(id=chunk_id, text=body, source=source, title=chunk_title))

    return chunks
