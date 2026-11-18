"""Direct content ingest: push host-provided documents straight into the corpus.

The crawler is the wrong tool for client-rendered (SPA) sites and cannot reach
private/localhost hosts (SSRF guard, by design). Direct ingest lets a trusted host
POST the real text of its pages; it is stored through the SAME sink, hashing, and
chunking the crawler uses, so retrieval treats crawled and ingested content
identically and re-ingesting unchanged content is a no-op (upsert by content hash).

Pure and dependency-injected (sink + embedder) so it unit-tests offline.
"""

from __future__ import annotations

from typing import Any, Callable
from urllib.parse import urlsplit

from copilot.crawl.crawler import CrawlResult, CrawlSink, should_reindex
from copilot.crawl.extract import content_hash, html_to_text
from copilot.knowledge.chunker import chunk_markdown, contextual_text, with_doc_title
from copilot.knowledge.embedder import Embedder, embed_passages


def ingest_documents(
    domain: str,
    documents: list[dict[str, Any]],
    *,
    sink: CrawlSink,
    embedder: Embedder,
    progress: Callable[..., None] | None = None,
) -> CrawlResult:
    """Store `documents` (each: url, title?, content, content_format?) under `domain`.

    content_format 'html' is converted to text; anything else is treated as
    text/markdown. Mirrors the crawler's upsert semantics and counters so ingest
    and crawl share the same CrawlResult shape and observability.
    """

    def report(**counters: int) -> None:
        if progress is None:
            return
        try:
            progress(**counters)
        except Exception:  # observability must never break ingest
            pass

    result = CrawlResult()
    site_id = sink.ensure_site(domain)
    report(urls_discovered=len(documents))

    for doc in documents:
        url = (doc.get("url") or "").strip()
        if not url:
            result.errors.append("(missing url): skipped")
            continue

        raw = doc.get("content") or ""
        fmt = (doc.get("content_format") or "text").lower()
        # Ingest is trusted host-provided content: convert the whole document
        # (main_only=False) rather than isolating a <main> region, and apply no
        # crawl quality/knowledge gates — the host chose to send exactly this.
        text = (html_to_text(raw, main_only=False) if fmt == "html" else raw).strip()
        if not text:
            result.errors.append(f"{url}: empty content")
            continue

        result.pages_fetched += 1
        chash = content_hash(text)
        if not should_reindex(sink.get_document_hash(site_id, url), chash):
            result.pages_skipped += 1
            report(
                pages_fetched=result.pages_fetched,
                pages_skipped=result.pages_skipped,
                chunks_indexed=result.chunks_indexed,
            )
            continue

        source = urlsplit(url).path or "/"
        title = (doc.get("title") or "").strip() or source
        chunks = with_doc_title(chunk_markdown(text, source), title)
        if not chunks:
            sink.replace_document(site_id, url, title, chash, [])
            report(
                pages_fetched=result.pages_fetched,
                pages_skipped=result.pages_skipped,
                chunks_indexed=result.chunks_indexed,
            )
            continue

        vectors = embed_passages(embedder, [contextual_text(c) for c in chunks])
        paired = list(zip(chunks, vectors))
        sink.replace_document(site_id, url, title, chash, paired)
        result.chunks_indexed += len(paired)
        report(
            pages_fetched=result.pages_fetched,
            pages_skipped=result.pages_skipped,
            chunks_indexed=result.chunks_indexed,
        )

    return result
