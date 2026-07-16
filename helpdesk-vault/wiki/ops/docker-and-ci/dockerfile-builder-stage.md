---
type: ops
tags: [ops, docker, ci]
updated: 2026-07-16
status: current
sources: ["Dockerfile"]
---

# Dockerfile — Builder Stage (`python:3.12-slim`)

1. **Bakes the embedding model FIRST, before any source is copied**: installs the
   pinned `fastembed` and instantiates `TextEmbedding('BAAI/bge-small-en-v1.5')`
   so the ONNX weights download into `HF_HOME=/opt/hf-cache`. Ordering matters:
   with the bake above the source `COPY`, the model layer is cached across code
   edits — previously every source change re-downloaded the model, and a
   HuggingFace outage (504s, 2026-07-16) blocked the whole test gate. The runtime
   image then needs **no network** to embed — critical for air-gapped deploys.
   See [[wiki/knowledge/rag-pipeline]].
2. Copies `pyproject.toml`, `src/`, `tests/`, `manifests/`, and `examples/`.
3. `pip install -e ".[dev,embeddings,postgres,crawl]"` — all extras incl. dev/test
   deps (keep the standalone fastembed pin in step 1 in sync with `[embeddings]`).
4. Runs `python -m pytest -q` **in the builder** — the CI gate (see
   [[wiki/ops/testing/docker-first-ci]]). If tests fail, the image never builds.

Part of [[wiki/ops/docker-and-ci]].
