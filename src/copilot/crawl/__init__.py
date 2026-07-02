"""Admin-triggered crawler: ingest a host site's PUBLIC content into pgvector.

Crawls only what a browser could see (robots-respecting, same-domain, public URLs),
never the host's database. SSRF-guarded: every URL is re-resolved and rejected if it
points at a private/loopback/link-local address before any fetch.
"""

from copilot.crawl.crawler import CrawlResult, CrawlSink, crawl_site, should_reindex

__all__ = ["CrawlResult", "CrawlSink", "crawl_site", "should_reindex"]
