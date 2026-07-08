"""Crawl intelligence gates: main-content extraction, post-fetch quality gate,
embedding-centroid knowledge gate, force re-embed, and sitemap-index recursion.

All offline: fixture fetcher + in-memory sink + deterministic embedders. SSRF
resolution is monkeypatched to a public IP so crawl_site's base check passes.
"""

import pytest

from copilot.crawl import discovery, extract, ssrf
from copilot.crawl.crawler import crawl_site
from copilot.crawl.knowledge_score import KnowledgeClassifier
from tests.conftest import FakeEmbedder as BagOfWordsEmbedder
from tests.test_crawl import HTML, FakeEmbedder, InMemorySink, make_fetch

_PUBLIC = ["93.184.216.34"]


# ── Main-content extraction (2b) ───────────────────────────────────────────────


def test_extract_main_html_prefers_semantic_container():
    assert extract.extract_main_html("<div><main>  keep me </main></div>").strip() == "keep me"
    assert extract.extract_main_html("<article>art</article>") == "art"
    assert extract.extract_main_html('<div role="main">roled</div>') == "roled"
    assert extract.extract_main_html("<div>no container</div>") is None


def test_html_to_text_main_only_drops_chrome():
    pytest.importorskip("html2text")
    html = (
        "<html><body>"
        "<nav><a href='/a'>Home</a><a href='/b'>Shop</a><a href='/c'>Cart</a></nav>"
        "<main><h2>Returns</h2><p>Return within thirty days for a refund.</p></main>"
        "<footer>copyright</footer></body></html>"
    )
    text = extract.html_to_text(html)              # main_only=True by default
    assert "Return within thirty days" in text
    assert "Shop" not in text and "copyright" not in text
    # Legacy whole-document behavior still available.
    whole = extract.html_to_text(html, main_only=False)
    assert "Shop" in whole


def test_anchor_text_ratio_and_quality_gate():
    prose = "<p>" + ("This is a real paragraph of documentation. " * 8) + "</p>"
    keep, reason = extract.passes_quality_gate(prose, extract.html_to_text(prose))
    assert keep and reason == ""

    nav = "<body>" + "".join(f'<a href="/c{i}">Category number {i}</a> ' for i in range(20)) + "</body>"
    assert extract.anchor_text_ratio(nav) > 0.6
    keep, reason = extract.passes_quality_gate(nav, extract.html_to_text(nav))
    assert not keep and reason.startswith("navigation shell")

    thin = "<main><p>tiny</p></main>"
    keep, reason = extract.passes_quality_gate(thin, extract.html_to_text(thin))
    assert not keep and reason.startswith("thin content")


# ── Knowledge-centroid classifier (2c) ─────────────────────────────────────────


def test_knowledge_classifier_keep_drop_borderline():
    c = KnowledgeClassifier(BagOfWordsEmbedder(), margin=0.05)
    help_keep, _ = c.is_knowledge(
        "Help Center",
        "Frequently asked questions and answers. Our help center troubleshooting "
        "guide and support information about returns and shipping.",
    )
    cat_keep, cat_score = c.is_knowledge(
        "Buy Widget",
        "Add to cart and checkout. Buy this product now. Shopping basket price is "
        "fifty dollars. Proceed to purchase and pay at checkout for this product listing.",
    )
    border_keep, _ = c.is_knowledge("Zzz", "qqqq wwww eeee rrrr tttt yyyy uuuu")
    assert help_keep is True          # clearly knowledge → kept
    assert cat_keep is False          # clearly catalog-side → dropped
    assert cat_score < -0.05
    assert border_keep is True        # no signal → conservatively kept


# ── Quality gate wired into crawl_site ─────────────────────────────────────────


def _prose_page(title: str, body: str) -> tuple[int, str, str]:
    return (200, HTML, f"<html><head><title>{title}</title></head><body><p>{body}</p></body></html>")


def test_crawl_quality_gate_drops_nav_shell(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)
    base = "http://q.test/"
    nav_body = "".join(f'<a href="/c{i}">Category number {i}</a> ' for i in range(25))
    pages = {
        "http://q.test/robots.txt": (404, "text/plain", ""),
        "http://q.test/sitemap.xml": (404, "text/plain", ""),
        base: _prose_page(
            "Home",
            "Welcome to our support center. This page explains our return and refund "
            "policy in detail so you understand your options before you buy anything. "
            "You can return most items within thirty days of delivery for a full refund "
            "to your original payment method, provided they are unused and in the "
            'original packaging. Read more in our <a href="/nav">catalog</a> section.',
        ),
        "http://q.test/nav": (200, HTML, f"<html><head><title>Nav</title></head><body>{nav_body}</body></html>"),
    }
    sink = InMemorySink()
    result = crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=FakeEmbedder(),
        max_pages=50, user_agent="ua",
    )
    assert ("site-q.test", base) in sink.docs                        # prose page kept
    assert ("site-q.test", "http://q.test/nav") not in sink.docs     # nav shell dropped
    assert result.urls_filtered >= 1
    assert any("http://q.test/nav" in f and "quality gate" in f for f in result.filtered)


def test_crawl_quality_gate_keeps_article_despite_sitewide_nav(monkeypatch):
    # A clean <main> article wrapped in a heavy sitewide <nav> must be KEPT: the
    # anchor ratio is measured on the <main> region, not the whole page (else the
    # nav chrome would sink the exact layout main-extraction exists to rescue).
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)
    base = "http://q.test/"
    nav = "<nav>" + "".join(f'<a href="/c{i}">Category number {i}</a> ' for i in range(40)) + "</nav>"
    article = (
        "<main><h2>Return policy</h2><p>You can return most items within thirty "
        "days of delivery for a full refund to your original payment method. Items "
        "must be unused and in their original packaging. Start a return from your "
        "order history and print the prepaid label we email you.</p></main>"
    )
    pages = {
        "http://q.test/robots.txt": (404, "text/plain", ""),
        "http://q.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, f"<html><head><title>Returns</title></head><body>{nav}{article}<footer>x</footer></body></html>"),
    }
    sink = InMemorySink()
    result = crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=FakeEmbedder(),
        max_pages=50, user_agent="ua",
    )
    assert ("site-q.test", base) in sink.docs      # article kept despite the 40-link nav
    assert result.urls_filtered == 0
    chunks = sink.docs[("site-q.test", base)]["chunks"]
    assert any("Return policy" in c.title or "refund" in c.text for c, _ in chunks)


def test_crawl_quality_gate_can_be_disabled(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)
    base = "http://q.test/"
    pages = {
        "http://q.test/robots.txt": (404, "text/plain", ""),
        "http://q.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, "<html><head><title>Tiny</title></head><body><p>tiny</p></body></html>"),
    }
    sink = InMemorySink()
    result = crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=FakeEmbedder(),
        max_pages=50, user_agent="ua", quality_gate=False,
    )
    assert ("site-q.test", base) in sink.docs      # gate off → thin page indexed
    assert result.urls_filtered == 0


# ── Knowledge gate wired into crawl_site ───────────────────────────────────────


def _kg_pages():
    base = "http://k.test/"
    return base, {
        "http://k.test/robots.txt": (404, "text/plain", ""),
        "http://k.test/sitemap.xml": (404, "text/plain", ""),
        base: _prose_page(
            "Help",
            "Frequently asked questions and answers about returns, shipping, and our "
            "support policies. Our help center troubleshooting guide has instructions "
            "and documentation covering how to start a return, how refunds are issued, "
            "and how long delivery takes. Read the guide for detailed support "
            'information and answers. See the <a href="/products/widget">widget</a> page.',
        ),
        "http://k.test/products/widget": _prose_page(
            "Widget",
            "Add to cart and checkout. Buy this product now. Shopping basket price is "
            "fifty dollars. Proceed to purchase and pay at checkout for this product "
            "listing page with buy button and add to basket options for the catalog.",
        ),
    }


def test_crawl_knowledge_gate_drops_catalog_page(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)
    base, pages = _kg_pages()
    sink = InMemorySink()
    result = crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=BagOfWordsEmbedder(),
        max_pages=50, user_agent="ua", knowledge_gate=True,
    )
    assert ("site-k.test", base) in sink.docs                                  # help page kept
    assert ("site-k.test", "http://k.test/products/widget") not in sink.docs   # catalog dropped
    assert any("products/widget" in f and "low knowledge score" in f for f in result.filtered)


def test_crawl_knowledge_gate_off_keeps_catalog(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)
    base, pages = _kg_pages()
    sink = InMemorySink()
    crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=BagOfWordsEmbedder(),
        max_pages=50, user_agent="ua", knowledge_gate=False,
    )
    assert ("site-k.test", "http://k.test/products/widget") in sink.docs       # gate off → kept


def test_crawl_knowledge_gate_scoring_error_fails_neutral(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)

    class RaisingClassifier:
        def __init__(self, embedder, margin=0.05):
            pass

        def is_knowledge(self, title, text):
            raise RuntimeError("scoring blew up")

    monkeypatch.setattr("copilot.crawl.knowledge_score.KnowledgeClassifier", RaisingClassifier)
    base, pages = _kg_pages()
    sink = InMemorySink()
    crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=BagOfWordsEmbedder(),
        max_pages=50, user_agent="ua", knowledge_gate=True,
    )
    # A per-page scoring error fails NEUTRAL: both pages keep their Layer-1 verdict.
    assert ("site-k.test", "http://k.test/products/widget") in sink.docs


def test_crawl_knowledge_gate_construction_error_disables_gate(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)

    class BadClassifier:
        def __init__(self, embedder, margin=0.05):
            raise RuntimeError("prototype embedding failed")

    monkeypatch.setattr("copilot.crawl.knowledge_score.KnowledgeClassifier", BadClassifier)
    base, pages = _kg_pages()
    sink = InMemorySink()
    crawl_site(
        base, fetch=make_fetch(pages), sink=sink, embedder=BagOfWordsEmbedder(),
        max_pages=50, user_agent="ua", knowledge_gate=True,
    )
    assert ("site-k.test", "http://k.test/products/widget") in sink.docs       # gate disabled → kept


# ── force: bypass the content-hash short-circuit (2d) ──────────────────────────


def test_crawl_force_reembeds_unchanged(monkeypatch):
    pytest.importorskip("html2text")
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: _PUBLIC)
    base = "http://f.test/"
    pages = {
        "http://f.test/robots.txt": (404, "text/plain", ""),
        "http://f.test/sitemap.xml": (404, "text/plain", ""),
        base: _prose_page(
            "Home",
            "This is a sufficiently long page of real content describing our shipping "
            "and returns policies in enough detail that it comfortably clears the "
            "post-fetch quality gate. Standard shipping takes three to five business "
            "days, and returns are accepted within thirty days for a full refund.",
        ),
    }
    sink = InMemorySink()
    fetch = make_fetch(pages)
    emb = FakeEmbedder()
    crawl_site(base, fetch=fetch, sink=sink, embedder=emb, max_pages=50, user_agent="ua")
    forced = crawl_site(base, fetch=fetch, sink=sink, embedder=emb, max_pages=50, user_agent="ua", force=True)
    assert forced.pages_skipped == 0        # force bypasses the unchanged-hash skip
    assert forced.chunks_indexed >= 1       # content re-embedded despite identical hash


# ── Sitemap-index recursion (stretch, item 6) ──────────────────────────────────


def test_discovery_follows_sitemap_index_one_level():
    base = "http://s.test/"
    pages = {
        "http://s.test/robots.txt": (200, "text/plain", "Sitemap: http://s.test/sitemap.xml\n"),
        "http://s.test/sitemap.xml": (
            200, "application/xml",
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<sitemap><loc>http://s.test/sitemap-a.xml</loc></sitemap>"
            "<sitemap><loc>http://evil.test/sitemap-x.xml</loc></sitemap>"  # cross-domain child ignored
            "</sitemapindex>",
        ),
        "http://s.test/sitemap-a.xml": (
            200, "application/xml",
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<url><loc>http://s.test/deep-page</loc></url></urlset>",
        ),
        base: (200, HTML, "<p>home</p>"),
        "http://s.test/deep-page": (200, HTML, "<p>hi</p>"),
    }
    urls = discovery.discover_urls(base, make_fetch(pages), max_pages=50, user_agent="ua")
    assert "http://s.test/deep-page" in urls           # child sitemap's page was discovered
    assert not any("evil.test" in u for u in urls)      # cross-domain child sitemap not followed


def test_is_sitemap_index_detection():
    assert discovery.is_sitemap_index('<sitemapindex xmlns="x"><sitemap><loc>a</loc></sitemap></sitemapindex>')
    assert not discovery.is_sitemap_index('<urlset><url><loc>a</loc></url></urlset>')
    assert not discovery.is_sitemap_index("not xml at all")
