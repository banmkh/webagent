"""Crawler: discovery/caps/robots, extraction, and the full pipeline — all offline.

No network, no DB: an in-memory fetcher (fixture pages) + in-memory sink + a trivial
fake embedder drive the whole crawl. SSRF resolution is monkeypatched to a public IP.
"""

from copilot.crawl import discovery, extract, ssrf
from copilot.crawl.crawler import CrawlSink, crawl_site, should_reindex
from copilot.crawl.fetcher import Fetched
from copilot.knowledge.chunker import Chunk


# ── Test doubles ────────────────────────────────────────────────────────────


def make_fetch(pages: dict[str, tuple[int, str, str]]):
    """pages maps url -> (status, content_type, text); unknown urls → 404."""

    def _fetch(url: str) -> Fetched:
        status, ctype, text = pages.get(url, (404, "text/plain", ""))
        return Fetched(url=url, status=status, content_type=ctype, text=text)

    return _fetch


class InMemorySink(CrawlSink):
    def __init__(self) -> None:
        self.sites: dict[str, str] = {}
        # (site_id, url) -> {"title", "hash", "chunks"}
        self.docs: dict[tuple[str, str], dict] = {}

    def ensure_site(self, domain: str) -> str:
        return self.sites.setdefault(domain, f"site-{domain}")

    def get_document_hash(self, site_id: str, url: str):
        doc = self.docs.get((site_id, url))
        return None if doc is None else doc["hash"]

    def replace_document(self, site_id, url, title, chash, chunks):
        self.docs[(site_id, url)] = {"title": title, "hash": chash, "chunks": list(chunks)}


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0, 2.0, 3.0] for t in texts]


HTML = "text/html; charset=utf-8"


# ── Discovery ───────────────────────────────────────────────────────────────


def test_discovery_respects_robots_disallow():
    base = "http://site.test/"
    pages = {
        "http://site.test/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /private\n"),
        "http://site.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, '<a href="/public">pub</a> <a href="/private/secret">no</a>'),
        "http://site.test/public": (200, HTML, "<p>public</p>"),
    }
    urls = discovery.discover_urls(base, make_fetch(pages), max_pages=50, user_agent="copilot-crawler/0.1")
    assert "http://site.test/public" in urls
    assert not any("/private" in u for u in urls)


def test_discovery_uses_sitemap():
    base = "http://site.test/"
    pages = {
        "http://site.test/robots.txt": (200, "text/plain", "Sitemap: http://site.test/sitemap.xml\n"),
        "http://site.test/sitemap.xml": (
            200,
            "application/xml",
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<url><loc>http://site.test/from-sitemap</loc></url></urlset>",
        ),
        base: (200, HTML, "<p>home</p>"),
        "http://site.test/from-sitemap": (200, HTML, "<p>hi</p>"),
    }
    urls = discovery.discover_urls(base, make_fetch(pages), max_pages=50, user_agent="copilot-crawler/0.1")
    assert "http://site.test/from-sitemap" in urls


def test_discovery_stays_same_domain():
    base = "http://site.test/"
    pages = {
        "http://site.test/robots.txt": (404, "text/plain", ""),
        "http://site.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, '<a href="http://evil.test/x">off</a> <a href="/ok">ok</a>'),
        "http://site.test/ok": (200, HTML, "<p>ok</p>"),
    }
    urls = discovery.discover_urls(base, make_fetch(pages), max_pages=50, user_agent="copilot-crawler/0.1")
    assert all("site.test" in u for u in urls)
    assert not any("evil.test" in u for u in urls)


def test_discovery_honors_max_pages_cap():
    base = "http://site.test/"
    links = " ".join(f'<a href="/p{i}">{i}</a>' for i in range(20))
    pages = {
        "http://site.test/robots.txt": (404, "text/plain", ""),
        "http://site.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, links),
    }
    for i in range(20):
        pages[f"http://site.test/p{i}"] = (200, HTML, "<p>x</p>")
    urls = discovery.discover_urls(base, make_fetch(pages), max_pages=3, user_agent="copilot-crawler/0.1")
    assert len(urls) == 3


def test_extract_links_absolutizes_and_dedupes():
    html = '<a href="/a">a</a><a href="/a#frag">dup</a><a href="b">rel</a>'
    links = discovery.extract_links(html, "http://site.test/dir/")
    assert "http://site.test/a" in links
    assert "http://site.test/dir/b" in links
    assert len(links) == len(set(links))


# ── Extraction / upsert-by-hash ───────────────────────────────────────────────


def test_extract_title_and_hash_stable():
    html = "<html><head><title> My Page </title></head><body>hi</body></html>"
    assert extract.extract_title(html, "fallback") == "My Page"
    assert extract.extract_title("<html><body>x</body></html>", "fallback") == "fallback"
    assert extract.content_hash("abc") == extract.content_hash("abc")
    assert extract.content_hash("abc") != extract.content_hash("abd")


def test_should_reindex():
    assert should_reindex(None, "h1") is True       # new page
    assert should_reindex("h1", "h2") is True        # changed
    assert should_reindex("h1", "h1") is False       # unchanged → skip


# ── Full pipeline ─────────────────────────────────────────────────────────────


def _site_pages():
    # Bodies are real prose (>200 chars, few links) so they clear the post-fetch
    # quality gate; the single nav link keeps the anchor-text ratio low.
    base = "http://site.test/"
    return base, {
        "http://site.test/robots.txt": (404, "text/plain", ""),
        "http://site.test/sitemap.xml": (404, "text/plain", ""),
        base: (
            200,
            HTML,
            "<html><head><title>Home</title></head><body>"
            "<h2>Returns</h2><p>You can return most items within 30 days of "
            "delivery for a full refund to your original payment method. Items "
            "must be unused and in their original packaging. Start a return from "
            "your order history and print the prepaid label we email you.</p>"
            '<a href="/faq">faq</a></body></html>',
        ),
        "http://site.test/faq": (
            200,
            HTML,
            "<html><head><title>FAQ</title></head><body>"
            "<h2>Shipping</h2><p>Standard shipping takes three to five business "
            "days after your order is processed. Expedited shipping arrives in "
            "one to two business days. We ship to most countries; delivery times "
            "and customs fees vary by destination and are shown at checkout.</p>"
            "</body></html>",
        ),
    }


def test_crawl_site_end_to_end(monkeypatch):
    import pytest

    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["93.184.216.34"])
    base, pages = _site_pages()
    sink = InMemorySink()

    result = crawl_site(
        base,
        fetch=make_fetch(pages),
        sink=sink,
        embedder=FakeEmbedder(),
        max_pages=50,
        user_agent="copilot-crawler/0.1",
    )

    assert result.pages_fetched == 2
    assert result.pages_skipped == 0
    assert result.chunks_indexed >= 2
    assert result.errors == []
    # Documents landed under the crawled domain, chunk sources are relative paths.
    assert ("site-site.test", base) in sink.docs
    chunks = sink.docs[("site-site.test", "http://site.test/faq")]["chunks"]
    assert all(isinstance(c, Chunk) for c, _ in chunks)
    assert all(not c.source.startswith("http") for c, _ in chunks)


def test_crawl_site_skips_unchanged_on_second_run(monkeypatch):
    import pytest

    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["93.184.216.34"])
    base, pages = _site_pages()
    sink = InMemorySink()
    fetch = make_fetch(pages)
    embedder = FakeEmbedder()

    crawl_site(base, fetch=fetch, sink=sink, embedder=embedder, max_pages=50, user_agent="ua")
    second = crawl_site(base, fetch=fetch, sink=sink, embedder=embedder, max_pages=50, user_agent="ua")

    assert second.pages_fetched == 2
    assert second.pages_skipped == 2      # content_hash unchanged → skipped
    assert second.chunks_indexed == 0     # nothing re-embedded


def test_crawl_site_rejects_private_base(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["127.0.0.1"])
    sink = InMemorySink()
    try:
        crawl_site(
            "http://localhost/",
            fetch=make_fetch({}),
            sink=sink,
            embedder=FakeEmbedder(),
            max_pages=10,
            user_agent="ua",
        )
        assert False, "expected SsrfError"
    except ssrf.SsrfError:
        pass


def test_http_fetcher_max_bytes_sets_truncated(monkeypatch):
    import httpx

    from copilot.crawl.fetcher import HttpFetcher

    monkeypatch.setattr("copilot.crawl.fetcher.assert_url_allowed", lambda url, allow_private=False: None)
    fetcher = HttpFetcher(timeout=1.0, user_agent="t", max_bytes=100)
    fetcher._client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, headers={"content-type": "application/json"}, content=b"x" * 500))
    )
    big = fetcher("http://example.test/a")
    assert big.truncated is True and len(big.text) <= 100
    fetcher._client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, headers={"content-type": "application/json"}, content=b"{}"))
    )
    small = fetcher("http://example.test/a")
    assert small.truncated is False and small.text == "{}"
