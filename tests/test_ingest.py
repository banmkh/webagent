"""Direct ingest pipeline — offline, using the crawler's in-memory sink + fake embedder."""

from copilot.ingest import ingest_documents
from tests.test_crawl import FakeEmbedder, InMemorySink


def test_ingest_stores_documents_and_chunks():
    sink = InMemorySink()
    docs = [
        {"url": "http://localhost:5173/game/1", "title": "Half-Life", "content": "Half-Life is a game."},
        {"url": "http://localhost:5173/faq", "content": "# FAQ\n\nRefunds within 14 days."},
    ]
    result = ingest_documents("localhost:5173", docs, sink=sink, embedder=FakeEmbedder())

    assert result.pages_fetched == 2
    assert result.pages_skipped == 0
    assert result.chunks_indexed >= 2
    site_id = sink.sites["localhost:5173"]
    assert (site_id, "http://localhost:5173/game/1") in sink.docs
    assert sink.docs[(site_id, "http://localhost:5173/game/1")]["title"] == "Half-Life"


def test_ingest_skips_unchanged_content_by_hash():
    sink = InMemorySink()
    docs = [{"url": "http://localhost:5173/faq", "content": "Refunds within 14 days."}]
    ingest_documents("localhost:5173", docs, sink=sink, embedder=FakeEmbedder())
    # Re-ingest identical content → upsert-by-hash skips re-embedding.
    result = ingest_documents("localhost:5173", docs, sink=sink, embedder=FakeEmbedder())
    assert result.pages_skipped == 1
    assert result.chunks_indexed == 0


def test_ingest_html_is_converted_to_text():
    sink = InMemorySink()
    docs = [{
        "url": "http://localhost:5173/p",
        "content": "<h1>Title</h1><p>Body text here.</p>",
        "content_format": "html",
    }]
    result = ingest_documents("localhost:5173", docs, sink=sink, embedder=FakeEmbedder())
    assert result.pages_fetched == 1
    site_id = sink.sites["localhost:5173"]
    stored = sink.docs[(site_id, "http://localhost:5173/p")]["chunks"]
    joined = " ".join(c.text for c, _ in stored)
    assert "Body text here" in joined
    assert "<p>" not in joined  # tags stripped


def test_ingest_records_error_for_empty_content():
    sink = InMemorySink()
    docs = [{"url": "http://localhost:5173/blank", "content": "   "}]
    result = ingest_documents("localhost:5173", docs, sink=sink, embedder=FakeEmbedder())
    assert result.pages_fetched == 0
    assert any("empty content" in e for e in result.errors)
