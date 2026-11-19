"""Embedder Protocol + FastEmbedEmbedder.

No module-level `import fastembed` anywhere in this file (or the package) —
importing `copilot.knowledge` must never require the optional `fastembed`
extra / pull the ONNX runtime. FastEmbedEmbedder imports fastembed lazily,
inside its constructor, only when a caller actually wants the real embedder.
"""

import os
from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        ...


# Asymmetric retrieval models expect a role prefix: e5 was trained on "query: " / "passage: "
# pairs and BGE-en on a query instruction. Embedding both sides bare (as before) costs recall —
# rag bench 2026-11-18: bge-small-en Hit@4 0.643 -> 0.704 with its instruction.
MODEL_PREFIXES: dict[str, tuple[str, str]] = {
    "BAAI/bge-small-en-v1.5": ("Represent this sentence for searching relevant passages: ", ""),
    "intfloat/multilingual-e5-small": ("query: ", "passage: "),
    "intfloat/multilingual-e5-large": ("query: ", "passage: "),
}

# Models fastembed does not list but whose HF repo ships an ONNX export we can register.
_CUSTOM_MODELS: dict[str, dict] = {
    "intfloat/multilingual-e5-small": {"dim": 384, "pooling": "MEAN", "model_file": "onnx/model.onnx"},
}


def _batch_size() -> int:
    """EMBED_BATCH_SIZE (default 16, clamped [1, 256]): passages embedded per ONNX run."""
    try:
        return max(1, min(256, int(os.environ.get("EMBED_BATCH_SIZE", "16"))))
    except ValueError:
        return 16


def embed_query(embedder: Embedder, query: str) -> list[float]:
    """Embed a search query with the model's query role (falls back to plain embed)."""
    fn = getattr(embedder, "embed_query", None)
    return fn(query) if callable(fn) else embedder.embed([query])[0]


def embed_passages(embedder: Embedder, texts: list[str]) -> list[list[float]]:
    """Embed corpus passages with the model's passage role (falls back to plain embed)."""
    fn = getattr(embedder, "embed_passages", None)
    return fn(texts) if callable(fn) else embedder.embed(texts)


class FastEmbedEmbedder:
    """Default production embedder, backed by the `fastembed` package (optional extra)."""

    def __init__(self, model_name: str) -> None:
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError(
                "fastembed is not installed. Install the optional 'embeddings' "
                "extra to use the default embedder: pip install 'copilot[embeddings]'"
            ) from exc
        _register_custom(TextEmbedding, model_name)
        self._model = TextEmbedding(model_name=model_name)
        self._query_prefix, self._passage_prefix = MODEL_PREFIXES.get(model_name, ("", ""))

    def embed(self, texts: list[str]) -> list[list[float]]:
        # fastembed's default batch is 256: with 512-token passages the attention tensors of one
        # batch reach several GB (measured: 511 chunks peaked at 8.7 GB and OOM-killed a 4 GB
        # server). Small batches keep RAM flat at the same throughput order on CPU.
        return [vec.tolist() for vec in self._model.embed(texts, batch_size=_batch_size())]

    def embed_query(self, query: str) -> list[float]:
        return self.embed([self._query_prefix + query])[0]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self.embed([self._passage_prefix + t for t in texts])


def _register_custom(text_embedding: type, model_name: str) -> None:
    spec = _CUSTOM_MODELS.get(model_name)
    if spec is None:
        return
    if any(m["model"] == model_name for m in text_embedding.list_supported_models()):
        return
    from fastembed.common.model_description import ModelSource, PoolingType

    text_embedding.add_custom_model(
        model=model_name,
        pooling=PoolingType[spec["pooling"]],
        normalization=True,
        sources=ModelSource(hf=model_name),
        dim=spec["dim"],
        model_file=spec["model_file"],
    )
