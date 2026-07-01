"""Tests for the knowledge/RAG package: chunker, loader, store, retriever,
retrieve_node, generate_node.

Offline and deterministic: FakeEmbedder (tests/conftest.py) replaces the real
fastembed-backed embedder everywhere. No test in this module imports fastembed.
"""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from copilot.knowledge import ABSTAIN_ANSWER
from copilot.knowledge.chunker import Chunk, chunk_markdown
from copilot.knowledge.loader import load_corpus
from copilot.knowledge.retriever import Retriever
from copilot.knowledge.store import KnowledgeStore
from copilot.nodes.generate import generate_node
from copilot.nodes.retrieve import retrieve_node
from copilot.result import STATUS_ANSWERED
from tests.conftest import FakeEmbedder

# ── chunker ──────────────────────────────────────────────────────────────────


def test_chunk_markdown_splits_on_headings():
    text = (
        "# Returns\n\nIntro text.\n\n"
        "## Policy\n\nBody one.\n\n"
        "## Start\n\nBody two.\n"
    )
    chunks = chunk_markdown(text, "returns.md")

    assert [c.title for c in chunks] == ["Returns", "Policy", "Start"]
    assert chunks[1].text == "Body one."
    assert chunks[2].text == "Body two."


def test_chunk_markdown_ids_are_source_plus_slug():
    text = "# Returns\n\nIntro.\n\n## What is your return policy?\n\nBody.\n"
    chunks = chunk_markdown(text, "returns.md")

    assert chunks[0].id == "returns.md#returns"
    assert chunks[1].id == "returns.md#what-is-your-return-policy"
    assert chunks[1].source == "returns.md"


def test_chunk_markdown_intro_title_falls_back_to_filename_without_h1():
    text = "Just some intro text, no H1.\n\n## Section\n\nBody.\n"
    chunks = chunk_markdown(text, "notes.txt")

    assert chunks[0].title == "notes.txt"


def test_chunk_markdown_skips_empty_sections():
    text = "## Empty\n\n## Filled\n\nActual content.\n"
    chunks = chunk_markdown(text, "f.md")

    assert len(chunks) == 1
    assert chunks[0].title == "Filled"


# ── loader ───────────────────────────────────────────────────────────────────


def test_load_corpus_relative_source(tmp_path):
    (tmp_path / "returns.md").write_text("# Returns\n\n## Policy\n\nBody.\n")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "shipping.md").write_text("# Shipping\n\n## Timing\n\nBody.\n")

    chunks = load_corpus(str(tmp_path))
    sources = {c.source for c in chunks}

    assert sources == {"returns.md", "sub/shipping.md"}
    for c in chunks:
        assert not Path(c.source).is_absolute()


def test_load_corpus_missing_dir_returns_empty():
    assert load_corpus("/nonexistent/knowledge/dir/xyz") == []


# ── store: cosine top-K ordering ────────────────────────────────────────────


def test_store_search_top_k_ordering():
    chunks = [
        Chunk(id="a#1", text="apples oranges fruit basket", source="a.md", title="Fruit basket"),
        Chunk(id="b#1", text="rockets satellites space explore mars", source="b.md", title="Space"),
        Chunk(id="c#1", text="apples oranges fruit", source="c.md", title="Fruit"),
    ]
    store = KnowledgeStore(FakeEmbedder())
    store.build(chunks)

    results = store.search("apples oranges fruit", k=2)

    assert [c.id for c, _ in results] == ["c#1", "a#1"]
    assert results[0][1] >= results[1][1] > 0


def test_store_search_empty_store_returns_empty():
    store = KnowledgeStore(FakeEmbedder())
    store.build([])

    assert store.search("anything", k=4) == []


# ── retriever: min_score filter ─────────────────────────────────────────────


def test_retriever_filters_by_min_score():
    chunks = [
        Chunk(id="a#1", text="apples oranges fruit", source="a.md", title="Fruit"),
        Chunk(id="b#1", text="rockets satellites space explore mars", source="b.md", title="Space"),
    ]
    store = KnowledgeStore(FakeEmbedder())
    store.build(chunks)
    retriever = Retriever(store, top_k=5, min_score=0.5)

    results = retriever.retrieve("apples oranges fruit")

    assert len(results) == 1
    assert results[0][0].id == "a#1"
    assert all(score >= 0.5 for _, score in results)


# ── retrieve_node ────────────────────────────────────────────────────────────


def test_retrieve_node_abstain_on_low_score(kb_index):
    state = {
        "message": "xylophone quantum wizardry nonsense",
        "host_context": {"session_ref": "s1", "user_ref": "u1", "page_url": "https://x"},
    }
    result = retrieve_node(state)

    assert result["status"] == STATUS_ANSWERED
    assert result["answer"] == ABSTAIN_ANSWER
    assert result["citations"] == []
    assert result["rag_results"] == []


def test_retrieve_node_returns_results_for_matching_query(kb_index):
    # Shares enough tokens with the "Policy" chunk body (return/items/refund)
    # to clear kb_min_score=0.3; see tests/conftest.py for the fixture corpus.
    state = {"message": "return items refund", "host_context": {}}
    result = retrieve_node(state)

    assert "status" not in result
    assert len(result["rag_results"]) > 0
    assert result["citations"][0]["source"] == "returns.md"


def test_retrieve_node_citation_has_no_url_without_base(kb_index, monkeypatch):
    # KB_SOURCE_BASE_URL unset → citations carry source+title but never a fabricated url.
    monkeypatch.delenv("KB_SOURCE_BASE_URL", raising=False)
    state = {"message": "return items refund", "host_context": {}}
    result = retrieve_node(state)

    assert result["citations"], "expected at least one citation"
    for c in result["citations"]:
        assert "url" not in c
        assert c["source"] and c["title"]


def test_retrieve_node_citation_url_from_base(kb_index, monkeypatch):
    # KB_SOURCE_BASE_URL set → each citation gets a resolvable url = base + source.
    monkeypatch.setenv("KB_SOURCE_BASE_URL", "https://help.example.com")
    state = {"message": "return items refund", "host_context": {}}
    result = retrieve_node(state)

    assert result["citations"], "expected at least one citation"
    for c in result["citations"]:
        assert c["url"] == "https://help.example.com/" + c["source"].lstrip("/")


def test_retrieve_node_no_absolute_path_in_citations(kb_index):
    state = {"message": "return items refund", "host_context": {}}
    result = retrieve_node(state)

    for c in result["citations"]:
        assert not c["source"].startswith("/")
    for r in result["rag_results"]:
        assert not r["source"].startswith("/")


def test_retrieve_node_never_leaks_host_context(kb_index):
    state = {
        "message": "return items refund",
        "host_context": {
            "session_ref": "SECRET-SESSION",
            "user_ref": "SECRET-USER",
            "page_url": "https://leak.example/SECRET-PAGE",
        },
    }
    result = retrieve_node(state)

    for r in result.get("rag_results", []):
        assert "SECRET-SESSION" not in r["text"]
        assert "SECRET-USER" not in r["text"]
        assert "SECRET-PAGE" not in r["text"]
    for c in result.get("citations", []):
        assert "SECRET-SESSION" not in c["source"]
        assert "SECRET-USER" not in c["source"]


def test_retrieve_node_uninitialized_index_abstains():
    # No kb_index fixture — index is uninitialized (or reset by a prior test).
    from copilot.knowledge import reset_knowledge_index

    reset_knowledge_index()
    state = {"message": "anything", "host_context": {}}
    result = retrieve_node(state)

    assert result["status"] == STATUS_ANSWERED
    assert result["answer"] == ABSTAIN_ANSWER


# ── generate_node ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_generate_node_grounded_answer_with_citations():
    state = {
        "message": "What is your return policy?",
        "host_context": {
            "session_ref": "s1",
            "user_ref": "u1",
            "page_url": "https://leak.example/page",
        },
        "rag_results": [
            {
                "source": "returns.md",
                "title": "What is your return policy?",
                "score": 0.9,
                "text": "You can return items within 30 days for a full refund.",
            }
        ],
        "citations": [{"source": "returns.md", "title": "What is your return policy?"}],
    }

    with patch("copilot.nodes.generate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = "You can return items within 30 days for a full refund."
        result = await generate_node(state)

    assert result["status"] == STATUS_ANSWERED
    assert "30 days" in result["answer"]
    assert result["citations"] == [{"source": "returns.md", "title": "What is your return policy?"}]

    # No absolute path in citations.
    for c in result["citations"]:
        assert not c["source"].startswith("/")

    # host_context never leaked into the answer.
    assert "s1" not in result["answer"]
    assert "https://leak.example" not in result["answer"]

    # host_context never leaked into the LLM prompt; no tool/function schema attached.
    sent_messages = mock_llm.await_args.args[0]
    combined = " ".join(m["content"] for m in sent_messages)
    assert "s1" not in combined
    assert "https://leak.example" not in combined
    assert "tools" not in mock_llm.await_args.kwargs
    assert "functions" not in mock_llm.await_args.kwargs
    assert mock_llm.await_args.kwargs.get("temperature") == 0.0


@pytest.mark.asyncio
async def test_generate_node_abstain_sentinel_maps_to_fixed_string():
    state = {
        "message": "unrelated question",
        "host_context": {},
        "rag_results": [
            {"source": "a.md", "title": "A", "score": 0.5, "text": "irrelevant text"}
        ],
        "citations": [{"source": "a.md", "title": "A"}],
    }

    with patch("copilot.nodes.generate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = "<ABSTAIN>"
        result = await generate_node(state)

    assert result["status"] == STATUS_ANSWERED
    assert result["answer"] == ABSTAIN_ANSWER
    assert result["citations"] == []


@pytest.mark.asyncio
async def test_generate_node_llm_exception_abstains():
    state = {
        "message": "What is your return policy?",
        "host_context": {},
        "rag_results": [
            {"source": "returns.md", "title": "Policy", "score": 0.9, "text": "Body."}
        ],
        "citations": [{"source": "returns.md", "title": "Policy"}],
    }

    with patch("copilot.nodes.generate.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.side_effect = RuntimeError("upstream error")
        result = await generate_node(state)

    assert result["status"] == STATUS_ANSWERED
    assert result["answer"] == ABSTAIN_ANSWER
    assert result["citations"] == []
