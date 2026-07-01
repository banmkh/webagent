"""Corpus loader: glob markdown/text files under knowledge_dir, chunk each.

Dir-based and synchronous — a documented seam for a future crawler/sitemap
sync, which can replace this function without touching the rest of the
knowledge package.
"""

from pathlib import Path

from copilot.knowledge.chunker import Chunk, chunk_markdown


def load_corpus(knowledge_dir: str) -> list[Chunk]:
    """Load and chunk all `.md`/`.txt` files under knowledge_dir.

    `source` on each Chunk is the file path relative to knowledge_dir (never
    absolute) so citations never leak filesystem layout. Missing dir -> [].
    """
    root = Path(knowledge_dir)
    if not root.is_dir():
        return []

    root_resolved = root.resolve()
    paths = sorted(
        list(root.glob("**/*.md")) + list(root.glob("**/*.txt")),
        key=lambda p: str(p.relative_to(root)),
    )

    chunks: list[Chunk] = []
    for path in paths:
        # Containment guard: skip anything that resolves outside knowledge_dir
        # (e.g. a symlink pointing elsewhere), so corpus content and citation
        # labels can only come from within the configured directory.
        if not path.resolve().is_relative_to(root_resolved):
            continue
        text = path.read_text(encoding="utf-8")
        source = str(path.relative_to(root))
        chunks.extend(chunk_markdown(text, source))
    return chunks
