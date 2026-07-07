"""URL discovery: robots.txt (respect Disallow) → sitemap.xml → same-domain BFS.

All fetching goes through an injected `Fetcher`, so discovery is unit-tested against
local fixtures with no network. Same-domain and http/https-only are enforced here;
per-fetch SSRF re-resolution is enforced by the fetcher.
"""

from __future__ import annotations

import re
from urllib import robotparser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from copilot.crawl.fetcher import Fetcher

_HREF_RE = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']([^"'#]+)["']""", re.IGNORECASE)


def same_domain(base_url: str, url: str) -> bool:
    return urlsplit(base_url).netloc.lower() == urlsplit(url).netloc.lower()


def _normalize(url: str) -> str:
    """Drop fragment; keep scheme/host/path/query. Trailing-slash left as-is."""
    parts = urlsplit(url)
    clean = parts._replace(fragment="")
    return clean.geturl()


def extract_links(html: str, page_url: str) -> list[str]:
    """Absolute, same-domain, http/https links found in `html`, de-duped in order."""
    out: list[str] = []
    seen: set[str] = set()
    for href in _HREF_RE.findall(html):
        absolute = _normalize(urljoin(page_url, href))
        if urlsplit(absolute).scheme not in ("http", "https"):
            continue
        if not same_domain(page_url, absolute):
            continue
        if absolute not in seen:
            seen.add(absolute)
            out.append(absolute)
    return out


def parse_sitemap(xml_text: str) -> list[str]:
    """Extract <loc> URLs from a sitemap or sitemap index (namespace-agnostic)."""
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        return []
    locs: list[str] = []
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] == "loc" and el.text:
            locs.append(el.text.strip())
    return locs


def _load_robots(base_url: str, fetch: Fetcher) -> tuple[robotparser.RobotFileParser, str]:
    """Fetch robots.txt once; return the parser and the raw text (for Sitemap: lines)."""
    parts = urlsplit(base_url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    rp = robotparser.RobotFileParser()
    rp.set_url(robots_url)
    text = ""
    try:
        res = fetch(robots_url)
        if res.status < 400 and res.text:
            text = res.text
    except Exception:
        text = ""
    rp.parse(text.splitlines())  # empty → allow all
    return rp, text


def _sitemaps_from_robots(text: str) -> list[str]:
    return [
        line.split(":", 1)[1].strip()
        for line in text.splitlines()
        if line.lower().startswith("sitemap:")
    ]


def discover_urls(
    base_url: str,
    fetch: Fetcher,
    max_pages: int,
    user_agent: str,
    url_filter=None,
) -> list[str]:
    """Return an ordered, deduped, robots-allowed, same-domain URL list (≤ max_pages).

    robots.txt Disallow is respected; sitemap.xml URLs (from robots or /sitemap.xml)
    seed the list; a same-domain BFS from base_url fills any remainder.

    `url_filter` (a `UrlFilter`-shaped object with .allow(url) -> bool) is applied
    HERE, during discovery, so filtered-out urls never consume the max_pages budget.
    It can only narrow the same-domain candidate set, never widen it.
    """
    base_url = _normalize(base_url)
    parts = urlsplit(base_url)

    rp, robots_text = _load_robots(base_url, fetch)

    def allowed(url: str) -> bool:
        try:
            return rp.can_fetch(user_agent, url)
        except Exception:
            return True

    ordered: list[str] = []
    seen: set[str] = set()

    def add(url: str) -> None:
        url = _normalize(url)
        if url in seen or not same_domain(base_url, url) or not allowed(url):
            return
        seen.add(url)  # mark first so a filtered url is not re-judged on every re-link
        # The base url is never filtered: with a narrow include scope ("/docs/*")
        # the landing page must still be crawled or BFS has no link source at all.
        if url_filter is not None and url != base_url and not url_filter.allow(url):
            return
        ordered.append(url)

    add(base_url)

    # Sitemaps: Sitemap: lines from the (already-fetched) robots text, then the
    # conventional /sitemap.xml. Restricted to same-domain so a hostile robots.txt
    # can't turn the crawler into a confused-deputy fetcher of arbitrary URLs.
    sitemap_urls = _sitemaps_from_robots(robots_text)
    sitemap_urls.append(f"{parts.scheme}://{parts.netloc}/sitemap.xml")
    for sm in sitemap_urls:
        if not same_domain(base_url, sm):
            continue
        try:
            res = fetch(sm)
        except Exception:
            continue
        if res.status < 400 and res.text:
            for loc in parse_sitemap(res.text):
                add(loc)

    # BFS over same-domain links to fill up to the cap.
    queue = list(ordered)
    qi = 0
    while qi < len(queue) and len(ordered) < max_pages:
        current = queue[qi]
        qi += 1
        try:
            res = fetch(current)
        except Exception:
            continue
        if res.status >= 400 or "html" not in res.content_type.lower():
            continue
        for link in extract_links(res.text, current):
            before = len(ordered)
            add(link)
            if len(ordered) > before:
                queue.append(link)
            if len(ordered) >= max_pages:
                break

    return ordered[:max_pages]
