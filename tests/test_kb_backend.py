"""KB_BACKEND: keep hybrid in-memory retrieval while plans/tokens use Postgres."""

import dataclasses
from unittest.mock import patch

import pytest

from copilot.config import validate_config
from copilot.knowledge.index import get_knowledge_index, init_knowledge_index, reset_knowledge_index
from copilot.knowledge.retriever import Retriever

from tests.conftest import FakeEmbedder


@pytest.fixture(autouse=True)
def _reset():
    yield
    reset_knowledge_index()


def test_memory_backend_ignores_database_url(kb_config):
    cfg = dataclasses.replace(kb_config, database_url="postgresql://x/y", kb_backend="memory")
    with patch("copilot.knowledge.pg_index.PgKnowledgeIndex") as pg:
        init_knowledge_index(cfg, embedder=FakeEmbedder())
    pg.assert_not_called()
    assert isinstance(get_knowledge_index(), Retriever)


def test_auto_backend_uses_pg_when_database_url(kb_config):
    cfg = dataclasses.replace(kb_config, database_url="postgresql://x/y", kb_backend="auto")
    with patch("copilot.knowledge.pg_index.PgKnowledgeIndex") as pg:
        init_knowledge_index(cfg, embedder=FakeEmbedder())
    pg.assert_called_once()


def test_auto_backend_without_db_is_memory(kb_config):
    init_knowledge_index(dataclasses.replace(kb_config, kb_backend="auto"), embedder=FakeEmbedder())
    assert isinstance(get_knowledge_index(), Retriever)


@pytest.mark.parametrize("backend,db,ok", [("weird", "", False), ("pg", "", False), ("pg", "postgresql://x/y", True),
                                          ("memory", "", True)])
def test_validate_kb_backend(kb_config, backend, db, ok):
    cfg = dataclasses.replace(kb_config, kb_backend=backend, database_url=db)
    if ok:
        validate_config(cfg)
    else:
        with pytest.raises(RuntimeError):
            validate_config(cfg)


def test_fastembed_called_with_small_batches(monkeypatch):
    """fastembed's default batch (256) OOM-killed a 4 GB server; embed() must pass a small batch."""
    from copilot.knowledge import embedder as emb

    seen = {}

    class FakeModel:
        def embed(self, texts, batch_size=256):
            seen["batch_size"] = batch_size
            import numpy as np
            return [np.zeros(3) for _ in texts]

    e = emb.FastEmbedEmbedder.__new__(emb.FastEmbedEmbedder)
    e._model, e._query_prefix, e._passage_prefix = FakeModel(), "", ""
    monkeypatch.delenv("EMBED_BATCH_SIZE", raising=False)
    e.embed(["a", "b"])
    assert seen["batch_size"] == 16
    monkeypatch.setenv("EMBED_BATCH_SIZE", "999")
    e.embed(["a"])
    assert seen["batch_size"] == 256
    monkeypatch.setenv("EMBED_BATCH_SIZE", "junk")
    e.embed(["a"])
    assert seen["batch_size"] == 16
