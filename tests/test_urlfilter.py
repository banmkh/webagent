"""Layer-1 crawl-scope filtering: ID detection, templates, globs, budget protection."""

from copilot.crawl import discovery
from copilot.crawl.urlfilter import UrlFilter, is_id_segment, template_of
from tests.test_crawl import HTML, make_fetch

# ── ID segments & templates ──────────────────────────────────────────────────


def test_id_segments():
    assert is_id_segment("0d044b37-c56c-44ad-95fd-537943466697")  # uuid
    assert is_id_segment("48213")                                  # digits
    assert is_id_segment("a3f9c2e18b7d4f60a1b2")                   # long hex
    assert is_id_segment("B0C3H2K9L1")                             # opaque token w/ digits
    assert not is_id_segment("getting-started")
    assert not is_id_segment("docs")
    assert not is_id_segment("faq.html")
    assert not is_id_segment("top-10-games")     # content slug with a number
    assert not is_id_segment("guide-2024.html")  # dated doc, digit-sparse


def test_template_of_collapses_ids():
    assert template_of("http://s.test/game/0d044b37-c56c-44ad-95fd-537943466697") == "/game/{id}"
    assert template_of("http://s.test/docs/getting-started.html") == "/docs/getting-started.html"


# ── UrlFilter policy ─────────────────────────────────────────────────────────


def test_exclude_wins_and_records_reason():
    # A non-default path so this exercises the explicit-exclude branch, not the
    # built-in lexicon (which owns /cart* — see test_default_scopes_* below).
    flt = UrlFilter(exclude_paths=("/reports*",))
    assert flt.allow("http://s.test/docs/a") is True
    assert flt.allow("http://s.test/reports/q3") is False
    assert flt.skipped == [("http://s.test/reports/q3", "excluded by scope")]


def test_default_scopes_drop_transactional_paths_with_reason():
    flt = UrlFilter()  # defaults on
    assert flt.allow("http://s.test/docs/guide") is True
    assert flt.allow("http://s.test/cart") is False
    assert flt.allow("http://s.test/login?next=/x") is False
    assert flt.allow("http://s.test/account/settings") is False
    assert [r for _, r in flt.skipped] == ["default scope", "default scope", "default scope"]


def test_default_scopes_can_be_disabled():
    flt = UrlFilter(use_default_scopes=False)
    assert flt.allow("http://s.test/cart") is True     # no lexicon → crawled
    assert flt.allow("http://s.test/login") is True
    assert flt.skipped == []


def test_include_scope_restricts():
    flt = UrlFilter(include_paths=("/docs/*", "/faq*"))
    assert flt.allow("http://s.test/docs/guide.html") is True
    assert flt.allow("http://s.test/faq.html") is True
    assert flt.allow("http://s.test/game/123") is False
    assert flt.skipped[-1][1] == "outside include scope"


def test_template_cap_keeps_samples():
    flt = UrlFilter(max_per_template=2)
    urls = [f"http://s.test/game/{i}00{i}" for i in range(5)]
    allowed = [u for u in urls if flt.allow(u)]
    assert len(allowed) == 2                       # first N samples kept
    assert len(flt.skipped) == 3
    assert all("template /game/{id} over cap" in r for _, r in flt.skipped)


def test_non_id_paths_never_capped():
    flt = UrlFilter(max_per_template=1)
    assert flt.allow("http://s.test/docs/a.html")
    assert flt.allow("http://s.test/docs/b.html")  # same dir, no {id} → no cap
    assert flt.skipped == []


# ── Discovery integration: junk must not eat the page budget ─────────────────


def test_filtered_urls_do_not_consume_budget():
    base = "http://site.test/"
    catalog_links = "".join(f'<a href="/item/{i}000">i</a>' for i in range(20))
    pages = {
        "http://site.test/robots.txt": (200, "text/plain", ""),
        "http://site.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, catalog_links + '<a href="/docs/a">a</a><a href="/docs/b">b</a>'),
        "http://site.test/docs/a": (200, HTML, "<p>a</p>"),
        "http://site.test/docs/b": (200, HTML, "<p>b</p>"),
    }
    flt = UrlFilter(max_per_template=2)
    urls = discovery.discover_urls(
        base, make_fetch(pages), max_pages=6, user_agent="ua", url_filter=flt
    )
    # 20 catalog urls collapse to 2 samples; both docs pages fit inside the budget.
    assert "http://site.test/docs/a" in urls
    assert "http://site.test/docs/b" in urls
    assert sum("/item/" in u for u in urls) == 2
    assert len(flt.skipped) == 18


def test_base_url_is_never_filtered():
    base = "http://site.test/"
    pages = {
        "http://site.test/robots.txt": (200, "text/plain", ""),
        "http://site.test/sitemap.xml": (404, "text/plain", ""),
        base: (200, HTML, '<a href="/docs/a">a</a><a href="/game/1">g</a>'),
        "http://site.test/docs/a": (200, HTML, "<p>a</p>"),
    }
    flt = UrlFilter(include_paths=("/docs/*",))
    urls = discovery.discover_urls(
        base, make_fetch(pages), max_pages=10, user_agent="ua", url_filter=flt
    )
    assert base in urls                     # landing page survives a narrow include
    assert "http://site.test/docs/a" in urls
    assert not any("/game/" in u for u in urls)
