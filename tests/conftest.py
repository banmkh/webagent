"""Shared test fixtures: FakeEmbedder (offline, deterministic) + tmp KB corpus.

FakeEmbedder is a bag-of-words hashing embedder — no ML model, no network, no
fastembed import. A query sharing keywords with a chunk scores highest by
construction (shared words hash to the same vector dimensions), so top-K
ordering is reproducible across runs and CI machines.
"""

import hashlib
import re
from pathlib import Path

import pytest

from copilot.config import Config
from copilot.knowledge import init_knowledge_index, reset_knowledge_index

_DIM = 256


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * _DIM
            for word in _tokenize(text):
                idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % _DIM
                vec[idx] += 1.0
            vectors.append(vec)
        return vectors


def _write_corpus(kb_dir: Path) -> None:
    kb_dir.mkdir(parents=True, exist_ok=True)
    (kb_dir / "returns.md").write_text(
        "# Returns\n\n"
        "## What is your return policy?\n\n"
        "You can return items within 30 days for a full refund.\n\n"
        "## How do I start a return?\n\n"
        "Go to Order History and select Start a Return.\n"
    )
    (kb_dir / "shipping.md").write_text(
        "# Shipping\n\n"
        "## How long does shipping take?\n\n"
        "Standard shipping takes 3 to 5 business days.\n"
    )


@pytest.fixture
def kb_config(tmp_path) -> Config:
    kb_dir = tmp_path / "kb"
    _write_corpus(kb_dir)
    return Config(
        openrouter_api_key="",
        model="",
        host_api_base_url="",
        dev_verify_code="000000",
        plan_ttl_seconds=900,
        service_token="",
        dev_mode=True,
        knowledge_dir=str(kb_dir),
        kb_top_k=4,
        kb_min_score=0.3,
        embed_model="fake",
    )


@pytest.fixture
def kb_index(kb_config):
    """Initialize the knowledge index singleton with FakeEmbedder; reset after."""
    init_knowledge_index(kb_config, embedder=FakeEmbedder())
    yield kb_config
    reset_knowledge_index()
