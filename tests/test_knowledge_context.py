"""Retrieval-quality changes from the 2026-11-18 Vietnamese RAG bench (plan rag-partner-kb R1).

- the page title travels with every chunk (doc_title) and into what is embedded / shown;
- an H1-only preamble is not a chunk;
- Vietnamese headings slugify to readable ids;
- queries and passages are embedded with the model's role prefixes.

Offline: FakeEmbedder / recording embedders only, never fastembed.
"""

from copilot.knowledge.chunker import (
    Chunk,
    chunk_markdown,
    contextual_text,
    display_title,
    fold_diacritics,
    with_doc_title,
)
from copilot.knowledge.embedder import MODEL_PREFIXES, embed_passages, embed_query
from copilot.knowledge.store import KnowledgeStore
from copilot.nodes.retrieve import retrieve_node
from tests.conftest import FakeEmbedder

SHIRT = "# Áo sơ mi đỏ\n\n## Thông tin sản phẩm\n\n- Giá: 250.000đ.\n"


def test_h1_only_preamble_is_not_a_chunk_and_title_travels():
    chunks = chunk_markdown(SHIRT, "sp-ao-so-mi-do.md")
    assert [c.title for c in chunks] == ["Thông tin sản phẩm"]
    assert chunks[0].doc_title == "Áo sơ mi đỏ"


def test_preamble_with_content_is_kept():
    chunks = chunk_markdown("# Returns\n\nIntro text.\n\n## Policy\n\nBody.\n", "returns.md")
    assert [c.title for c in chunks] == ["Returns", "Policy"]
    assert chunks[0].doc_title == "Returns"


def test_vietnamese_heading_slugifies_readably():
    chunks = chunk_markdown("## Chính sách đổi trả\n\nBody.\n", "doi-tra.md")
    assert chunks[0].id == "doi-tra.md#chinh-sach-doi-tra"
    assert fold_diacritics("Đổi trả hàng") == "Doi tra hang"


def test_contextual_text_and_display_title():
    c = chunk_markdown(SHIRT, "sp.md")[0]
    assert display_title(c) == "Áo sơ mi đỏ — Thông tin sản phẩm"
    assert contextual_text(c) == "Áo sơ mi đỏ — Thông tin sản phẩm\n- Giá: 250.000đ."
    same = Chunk(id="x", text="Body", source="x.md", title="Returns", doc_title="Returns")
    assert display_title(same) == "Returns"  # no "Returns — Returns"
    bare = Chunk(id="y", text="Body", source="y.md", title="Policy")
    assert contextual_text(bare) == "Policy\nBody"


def test_with_doc_title_fills_only_missing():
    chunks = chunk_markdown("## A\n\nBody.\n", "/help/a") + chunk_markdown(SHIRT, "/p")
    filled = with_doc_title(chunks, "  Help centre  ")
    assert [c.doc_title for c in filled] == ["Help centre", "Áo sơ mi đỏ"]


class _RoleEmbedder(FakeEmbedder):
    """Records which role each text was embedded with."""

    def __init__(self):
        self.queries: list[str] = []
        self.passages: list[str] = []

    def embed_query(self, query):
        self.queries.append(query)
        return self.embed([query])[0]

    def embed_passages(self, texts):
        self.passages.extend(texts)
        return self.embed(texts)


def test_store_embeds_contextual_passages_and_query_role():
    emb = _RoleEmbedder()
    store = KnowledgeStore(emb)
    blue = Chunk(id="b", text="Giá: 250.000đ", source="b.md", title="Thông tin sản phẩm", doc_title="Áo sơ mi xanh")
    red = Chunk(id="r", text="Giá: 250.000đ", source="r.md", title="Thông tin sản phẩm", doc_title="Áo sơ mi đỏ")
    store.build([blue, red])
    assert emb.passages == [contextual_text(blue), contextual_text(red)]
    # identical bodies are now told apart by their page title
    top = store.search("áo sơ mi đỏ giá", k=1)
    assert top[0][0].id == "r" and emb.queries == ["áo sơ mi đỏ giá"]


def test_role_helpers_fall_back_to_plain_embed():
    plain = FakeEmbedder()
    assert embed_query(plain, "hi") == plain.embed(["hi"])[0]
    assert embed_passages(plain, ["a", "b"]) == plain.embed(["a", "b"])


def test_e5_prefixes_registered():
    assert MODEL_PREFIXES["intfloat/multilingual-e5-small"] == ("query: ", "passage: ")


def test_retrieve_node_shows_page_qualified_title(monkeypatch):
    chunk = chunk_markdown(SHIRT, "sp-ao-so-mi-do.md")[0]

    class _Index:
        def retrieve(self, query):
            return [(chunk, 0.9)]

    monkeypatch.setattr("copilot.nodes.retrieve.get_knowledge_index", lambda: _Index())
    out = retrieve_node({"message": "giá áo đỏ"})
    assert out["rag_results"][0]["title"] == "Áo sơ mi đỏ — Thông tin sản phẩm"
    assert out["citations"][0]["title"] == "Áo sơ mi đỏ — Thông tin sản phẩm"


# ── diacritic-aware lexical routing ──────────────────────────────────────────


def _vi_store():
    chunks = [
        Chunk(id="pay", text="Thanh toán bằng thẻ hoặc ví MoMo.", source="p.md",
              title="Thanh toán", doc_title="Thanh toán"),
        Chunk(id="ship", text="Phí giao hàng nội thành là 25.000đ mỗi đơn.", source="s.md",
              title="Phí giao hàng nội thành", doc_title="Giao hàng"),
        Chunk(id="shoe", text="Giày được đổi trả trong 15 ngày.", source="g.md",
              title="Đổi trả giày", doc_title="Đổi trả"),
    ]
    store = KnowledgeStore(FakeEmbedder())
    store.build(chunks)
    return store


def test_unaccented_vietnamese_is_detected_but_english_and_accented_are_not():
    store = _vi_store()
    assert store.is_unaccented_vietnamese("phi giao hang noi thanh bao nhieu")
    assert not store.is_unaccented_vietnamese("phí giao hàng nội thành")  # accented: dense only
    assert not store.is_unaccented_vietnamese("how much is shipping")  # English: dense only
    assert not store.is_unaccented_vietnamese("")


def test_unaccented_query_finds_the_section_dense_alone_misses():
    store = _vi_store()
    # FakeEmbedder hashes raw words, so "phi"/"giao"/"hang" never meet "phí"/"giao"/"hàng":
    # only the folded BM25 ranking can bring the shipping section to the top.
    top = store.search("phi hang noi", k=1)
    assert top[0][0].id == "ship"
    assert -1.0 <= top[0][1] <= 1.0  # the returned score is still the cosine
