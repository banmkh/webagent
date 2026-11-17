"""Crawl orchestration: discover → fetch → extract → chunk → embed → upsert.

`crawl_site` is dependency-injected (`fetch`, `sink`, `embedder`) so the whole
pipeline runs offline in tests over local fixtures with an in-memory sink + fake
embedder. `PgCrawlSink` is the production sink (Postgres/pgvector). Upsert-by-hash:
a page whose extracted-text hash is unchanged skips re-embedding.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Callable, Protocol
from urllib.parse import urlsplit

from copilot.crawl.discovery import discover_urls
from copilot.crawl.extract import (
    content_hash,
    extract_main_html,
    extract_title,
    html_to_text,
    passes_quality_gate,
)
from copilot.crawl.fetcher import Fetcher
from copilot.crawl.ssrf import assert_url_allowed
from copilot.knowledge.chunker import Chunk, chunk_markdown, contextual_text, with_doc_title
from copilot.knowledge.embedder import Embedder, embed_passages


@dataclass
class CrawlResult:
    pages_fetched: int = 0
    pages_skipped: int = 0
    chunks_indexed: int = 0
    urls_filtered: int = 0                            # dropped by scope/template filter
    errors: list[str] = field(default_factory=list)
    filtered: list[str] = field(default_factory=list)  # "url: reason" samples

    def as_dict(self) -> dict[str, object]:
        return {
            "pages_fetched": self.pages_fetched,
            "pages_skipped": self.pages_skipped,
            "chunks_indexed": self.chunks_indexed,
            "urls_filtered": self.urls_filtered,
            "errors": list(self.errors),
            "filtered": list(self.filtered),
        }


class CrawlSink(Protocol):
    """Storage seam for the crawler. `PgCrawlSink` is the production implementation."""

    def ensure_site(self, domain: str) -> str:
        """Return the site id for `domain`, creating the row if needed."""
        ...

    def get_document_hash(self, site_id: str, url: str) -> str | None:
        """Return the stored content_hash for (site_id, url), or None if new."""
        ...

    def replace_document(
        self,
        site_id: str,
        url: str,
        title: str,
        chash: str,
        chunks: list[tuple[Chunk, list[float]]],
    ) -> None:
        """Upsert the document row and replace all its chunks with the given ones."""
        ...


def should_reindex(old_hash: str | None, new_hash: str) -> bool:
    """True when the page is new or its content changed (→ needs re-embedding)."""
    return old_hash is None or old_hash != new_hash


def crawl_site(
    base_url: str,
    *,
    fetch: Fetcher,
    sink: CrawlSink,
    embedder: Embedder,
    max_pages: int,
    user_agent: str,
    progress: Callable[..., None] | None = None,
    allow_private: bool = False,
    include_paths: tuple[str, ...] = (),
    exclude_paths: tuple[str, ...] = (),
    max_per_template: int = 3,
    use_default_scopes: bool = True,
    quality_gate: bool = True,
    knowledge_gate: bool = False,
    knowledge_margin: float = 0.05,
    force: bool = False,
) -> CrawlResult:
    """Crawl public content from base_url and upsert it into `sink`.

    `progress`, when given, is called with keyword counters as the crawl advances
    (`urls_discovered=` once after discovery, then the running `pages_fetched=` /
    `pages_skipped=` / `chunks_indexed=` totals as each page is processed). It lets
    a monitoring layer observe the run live; it never affects crawl behavior, and
    any exception it raises is swallowed so tracking can't break a crawl.

    Content gates (each only ever NARROWS the discovered, same-domain, SSRF-checked,
    urlfilter-passed set; every drop is recorded in `result.filtered`/`urls_filtered`):
      - `use_default_scopes` merges DEFAULT_EXCLUDE_PATHS into the pre-fetch filter.
      - `quality_gate` drops post-fetch navigation shells / thin pages.
      - `knowledge_gate` drops pages a keep/drop embedding centroid scores as clearly
        catalog-side (needs `embedder`; borderline pages are kept).
    A gate that raises fails NEUTRAL — the page keeps its Layer-1 verdict and is
    indexed. `force` bypasses the content-hash short-circuit (re-embed every page).
    """

    def report(**counters: int) -> None:
        if progress is None:
            return
        try:
            progress(**counters)
        except Exception:  # observability must never break the crawl
            pass

    def drop(url: str, reason: str) -> None:
        """Record a post-fetch gate drop through the same plumbing as pre-fetch skips."""
        result.urls_filtered += 1
        if len(result.filtered) < 20:
            result.filtered.append(f"{url}: {reason}")

    result = CrawlResult()
    assert_url_allowed(base_url, allow_private=allow_private)  # fail closed before any discovery/fetch

    domain = urlsplit(base_url).netloc.lower()
    site_id = sink.ensure_site(domain)

    # Scope/template filtering happens inside discovery so junk urls (catalog
    # pages, excluded areas) never consume the max_pages budget.
    from copilot.crawl.urlfilter import UrlFilter

    flt = UrlFilter(
        include_paths=tuple(include_paths),
        exclude_paths=tuple(exclude_paths),
        max_per_template=max_per_template,
        use_default_scopes=use_default_scopes,
    )
    urls = discover_urls(base_url, fetch, max_pages, user_agent, url_filter=flt)
    result.urls_filtered = len(flt.skipped)
    result.filtered = flt.skip_summary()
    report(urls_discovered=len(urls))

    # The knowledge classifier embeds its prototypes ONCE here; a construction
    # failure disables the gate (fail neutral) rather than aborting the crawl.
    classifier = None
    if knowledge_gate:
        try:
            from copilot.crawl.knowledge_score import KnowledgeClassifier

            classifier = KnowledgeClassifier(embedder, margin=knowledge_margin)
        except Exception:
            classifier = None

    for url in urls:
        try:
            res = fetch(url)
        except Exception as exc:  # SSRF rejection, timeout, connection error
            result.errors.append(f"{url}: {type(exc).__name__}: {exc}")
            continue
        if res.status >= 400 or "html" not in res.content_type.lower():
            result.errors.append(f"{url}: skipped (status={res.status}, type={res.content_type!r})")
            continue

        result.pages_fetched += 1
        # Isolate the main-content region ONCE so both the extracted text and the
        # quality gate's anchor-ratio measure the SAME fragment. Measuring the ratio
        # over the whole page would let a heavy sitewide <nav> outside <main> sink a
        # clean article — the exact layout main-extraction exists to rescue.
        main_html = extract_main_html(res.text) or res.text
        text = html_to_text(main_html, main_only=False)
        source = urlsplit(url).path or "/"
        title = extract_title(res.text, fallback=source)  # <title> lives in <head>, not <main>

        # Gate 2b: post-fetch quality. A gate exception fails neutral (page kept).
        if quality_gate:
            try:
                keep, reason = passes_quality_gate(main_html, text)
            except Exception:
                keep, reason = True, ""
            if not keep:
                drop(url, f"quality gate: {reason}")
                report(
                    pages_fetched=result.pages_fetched,
                    pages_skipped=result.pages_skipped,
                    chunks_indexed=result.chunks_indexed,
                )
                continue

        # Gate 2c: knowledge-centroid. Drops only clearly catalog-side pages;
        # borderline pages are kept, and any scoring error fails neutral.
        if classifier is not None:
            try:
                is_knowledge, score = classifier.is_knowledge(title, text)
            except Exception:
                is_knowledge, score = True, 0.0
            if not is_knowledge:
                drop(url, f"low knowledge score {score:.2f}")
                report(
                    pages_fetched=result.pages_fetched,
                    pages_skipped=result.pages_skipped,
                    chunks_indexed=result.chunks_indexed,
                )
                continue

        chash = content_hash(text)
        if not force and not should_reindex(sink.get_document_hash(site_id, url), chash):
            result.pages_skipped += 1
            report(
                pages_fetched=result.pages_fetched,
                pages_skipped=result.pages_skipped,
                chunks_indexed=result.chunks_indexed,
            )
            continue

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


# ── Production sink (Postgres/pgvector) ─────────────────────────────────────────


class PgCrawlSink:
    """CrawlSink backed by Postgres. Ensures the schema on construction."""

    def __init__(self, dsn: str) -> None:
        from copilot import db  # lazy: only when a real crawl runs

        self._db = db
        self._dsn = dsn
        db.ensure_schema(dsn)

    def ensure_site(self, domain: str) -> str:
        with self._db.connect(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM site WHERE domain=%s", (domain,))
                row = cur.fetchone()
                if row is not None:
                    return str(row[0])
                site_id = str(uuid.uuid4())
                cur.execute(
                    "INSERT INTO site (id, domain) VALUES (%s, %s) "
                    "ON CONFLICT (domain) DO UPDATE SET domain=EXCLUDED.domain RETURNING id",
                    (site_id, domain),
                )
                return str(cur.fetchone()[0])

    def get_document_hash(self, site_id: str, url: str) -> str | None:
        with self._db.connect(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT content_hash FROM document WHERE site_id=%s AND url=%s",
                    (site_id, url),
                )
                row = cur.fetchone()
                return None if row is None else row[0]

    def replace_document(
        self,
        site_id: str,
        url: str,
        title: str,
        chash: str,
        chunks: list[tuple[Chunk, list[float]]],
    ) -> None:
        with self._db.connect(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO document (id, site_id, url, title, content_hash, fetched_at) "
                    "VALUES (%s, %s, %s, %s, %s, now()) "
                    "ON CONFLICT (site_id, url) DO UPDATE SET "
                    "title=EXCLUDED.title, content_hash=EXCLUDED.content_hash, fetched_at=now() "
                    "RETURNING id",
                    (str(uuid.uuid4()), site_id, url, title, chash),
                )
                doc_id = str(cur.fetchone()[0])
                # Replace chunks wholesale — simplest correct upsert for changed content.
                cur.execute("DELETE FROM chunk WHERE document_id=%s", (doc_id,))
                for ord_, (chunk, vector) in enumerate(chunks):
                    cur.execute(
                        "INSERT INTO chunk (id, document_id, ord, text, source, title, embedding) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s::vector)",
                        (
                            str(uuid.uuid4()),
                            doc_id,
                            ord_,
                            chunk.text,
                            chunk.source,
                            chunk.title,
                            self._db.format_vector(vector),
                        ),
                    )
            conn.commit()
