"""CLI: `python -m copilot.crawl <base_url>` — local-operator crawl (no auth gate).

Wires the real httpx fetcher + FastEmbed embedder + PgCrawlSink and prints the crawl
result as JSON. Requires DATABASE_URL (Postgres) and the `postgres`+`crawl`+`embeddings`
extras. The HTTP admin endpoint (POST /v1/admin/crawl) is the token-gated equivalent.
"""

from __future__ import annotations

import json
import sys

from copilot.config import load_config
from copilot.crawl.crawler import PgCrawlSink, crawl_site
from copilot.crawl.fetcher import HttpFetcher
from copilot.knowledge.embedder import FastEmbedEmbedder


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m copilot.crawl <base_url>", file=sys.stderr)
        return 2
    base_url = argv[0]
    cfg = load_config()
    if not cfg.database_url:
        print("DATABASE_URL is not set; the crawler requires Postgres.", file=sys.stderr)
        return 1

    fetcher = HttpFetcher(cfg.crawl_timeout, cfg.crawl_user_agent)
    try:
        result = crawl_site(
            base_url,
            fetch=fetcher,
            sink=PgCrawlSink(cfg.database_url),
            embedder=FastEmbedEmbedder(cfg.embed_model),
            max_pages=cfg.crawl_max_pages,
            user_agent=cfg.crawl_user_agent,
            knowledge_gate=cfg.crawl_knowledge_gate,
            knowledge_margin=cfg.crawl_knowledge_margin,
        )
    finally:
        fetcher.close()
    print(json.dumps(result.as_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
