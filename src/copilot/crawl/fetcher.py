"""HTTP fetch primitive for the crawler, SSRF-guarded with redirects disabled.

`Fetched` is the fetch result shape both the crawler and discovery consume; tests
inject a fake fetcher returning `Fetched` from local fixtures (no network). The real
`HttpFetcher` re-runs the SSRF guard before every request and disables redirects, so
a redirect to an internal address cannot bypass the guard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from copilot.crawl.ssrf import SsrfError, assert_url_allowed

# Cap the bytes we read per page so a hostile target can't exhaust memory or feed a
# huge XML blob to the sitemap parser. Bounded further by crawl_timeout/max_pages.
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True)
class Fetched:
    url: str
    status: int
    content_type: str
    text: str
    truncated: bool = False   # body hit the byte cap and was cut short


# A fetcher is any callable url -> Fetched. Fixtures use a plain function.
Fetcher = Callable[[str], "Fetched"]


class HttpFetcher:
    """Real network fetcher over httpx. SSRF-guarded, redirects disabled, timeout-capped."""

    def __init__(
        self, timeout: float, user_agent: str, allow_private: bool = False, max_bytes: int = MAX_RESPONSE_BYTES
    ) -> None:
        import httpx  # module-level dep, imported here to keep this file cheap to import

        self._allow_private = allow_private
        self._max_bytes = max_bytes
        self._client: Any = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            headers={"User-Agent": user_agent},
        )

    def __call__(self, url: str) -> Fetched:
        # re-resolve + reject non-public on EVERY fetch (unless dev allow_private)
        assert_url_allowed(url, allow_private=self._allow_private)
        # Stream so we can stop reading once the byte cap is hit.
        with self._client.stream("GET", url) as resp:
            ctype = resp.headers.get("content-type", "")
            if resp.status_code >= 400:
                resp.read()  # drain to release the connection
                return Fetched(url=url, status=resp.status_code, content_type=ctype, text="")
            chunks: list[bytes] = []
            total = 0
            truncated = False
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > self._max_bytes:
                    truncated = True
                    break
                chunks.append(chunk)
            body = b"".join(chunks)
        text = body.decode(resp.encoding or "utf-8", errors="replace")
        return Fetched(url=url, status=resp.status_code, content_type=ctype, text=text, truncated=truncated)

    def close(self) -> None:
        self._client.close()


def guarded(fetch: Fetcher) -> Fetcher:
    """Wrap any fetcher so SsrfError is raised before the wrapped call runs."""

    def _inner(url: str) -> Fetched:
        assert_url_allowed(url)
        return fetch(url)

    return _inner


__all__ = ["Fetched", "Fetcher", "HttpFetcher", "SsrfError", "guarded"]
