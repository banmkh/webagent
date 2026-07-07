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
from copilot.crawl.extract import content_hash, extract_title, html_to_text
from copilot.crawl.fetcher import Fetcher
from copilot.crawl.ssrf import assert_url_allowed
from copilot.knowledge.chunker import Chunk, chunk_markdown
from copilot.knowledge.embedder import Embedder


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
) -> CrawlResult:
    """Crawl public content from base_url and upsert it into `sink`.

    `progress`, when given, is called with keyword counters as the crawl advances
    (`urls_discovered=` once after discovery, then the running `pages_fetched=` /
    `pages_skipped=` / `chunks_indexed=` totals as each page is processed). It lets
    a monitoring layer observe the run live; it never affects crawl behavior, and
    any exception it raises is swallowed so tracking can't break a crawl.
    """

    def report(**counters: int) -> None:
        if progress is None:
            return
        try:
            progress(**counters)
        except Exception:  # observability must never break the crawl
            pass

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
    )
    urls = discover_urls(base_url, fetch, max_pages, user_agent, url_filter=flt)
    result.urls_filtered = len(flt.skipped)
    result.filtered = flt.skip_summary()
    report(urls_discovered=len(urls))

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
        text = html_to_text(res.text)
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
        title = extract_title(res.text, fallback=source)
        chunks = chunk_markdown(text, source)
        if not chunks:
            sink.replace_document(site_id, url, title, chash, [])
            report(
                pages_fetched=result.pages_fetched,
                pages_skipped=result.pages_skipped,
                chunks_indexed=result.chunks_indexed,
            )
            continue
        vectors = embedder.embed([c.text for c in chunks])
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
