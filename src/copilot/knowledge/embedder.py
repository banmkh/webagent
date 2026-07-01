"""Embedder Protocol + FastEmbedEmbedder.

No module-level `import fastembed` anywhere in this file (or the package) —
importing `copilot.knowledge` must never require the optional `fastembed`
extra / pull the ONNX runtime. FastEmbedEmbedder imports fastembed lazily,
inside its constructor, only when a caller actually wants the real embedder.
"""

from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        ...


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
        self._model = TextEmbedding(model_name=model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [vec.tolist() for vec in self._model.embed(texts)]
