FROM python:3.12-slim AS builder

WORKDIR /app

# fastembed caches models under FASTEMBED_CACHE_PATH (its default is /tmp/fastembed_cache, NOT
# HF_HOME), so both point at /opt/hf-cache — the dir the runtime stage copies.
ENV HF_HOME=/opt/hf-cache \
    FASTEMBED_CACHE_PATH=/opt/hf-cache

# Bake the ONNX embedding model BEFORE copying any source, so this layer (and
# the pip layer above it) survives code edits — otherwise every source change
# re-downloads the model and a HuggingFace outage blocks the whole test gate.
# Keep the fastembed pin in sync with pyproject's [embeddings] extra and the
# model name in sync with the config.py EMBED_MODEL default.
RUN pip install --no-cache-dir fastembed==0.7.3
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
# Multilingual model used by Vietnamese deployments (EMBED_MODEL=intfloat/multilingual-e5-small,
# see wiki/knowledge/rag-pipeline/vietnamese-retrieval) — baked too so the server needs no download.
# fastembed does not list e5-small, so register it exactly like copilot.knowledge.embedder._CUSTOM_MODELS.
RUN python -c "from fastembed import TextEmbedding; from fastembed.common.model_description import ModelSource, PoolingType; TextEmbedding.add_custom_model(model='intfloat/multilingual-e5-small', pooling=PoolingType.MEAN, normalization=True, sources=ModelSource(hf='intfloat/multilingual-e5-small'), dim=384, model_file='onnx/model.onnx'); TextEmbedding('intfloat/multilingual-e5-small')"

COPY pyproject.toml ./
COPY src/ ./src/
COPY tests/ ./tests/
# Host action manifests — shipped so the suite validates them and the image is
# self-contained (runtime also mounts them via a compose volume).
COPY manifests/ ./manifests/
# Example site profile — the suite validates the shipped sample parses.
COPY examples/ ./examples/
# Bench script — builder-only, so tests/test_ui_bench.py runs in CI instead of skipping.
COPY scripts/ ./scripts/

# Install dev + embeddings + postgres + crawl extras so we can bake the model and
# run the full suite (integration tests still skip cleanly without DATABASE_URL).
RUN pip install --no-cache-dir -e ".[dev,embeddings,postgres,crawl]"

RUN python -m pytest -q

FROM python:3.12-slim AS runtime

RUN useradd --no-create-home --shell /bin/false copilot \
    # Log dir owned by the runtime user: a fresh named volume copies this ownership, so the
    # trace/usage JSONL files are writable (a root-owned volume silently dropped every line).
    && mkdir -p /var/log/copilot && chown copilot:copilot /var/log/copilot

WORKDIR /app

COPY pyproject.toml ./
COPY src/ ./src/
# KB corpus so the knowledge index is non-empty at runtime. Lives in the
# Obsidian vault (helpdesk-vault/) since the 2026-07-09 docs/ → vault move;
# keep this path in sync with the config.py KNOWLEDGE_DIR default.
COPY helpdesk-vault/knowledge/ ./helpdesk-vault/knowledge/
# Built-in host action manifests (also mountable via a compose volume at runtime).
COPY manifests/ ./manifests/

# Runtime needs fastembed (the embeddings extra) so the KB actually works in the
# container — without it, init_knowledge_index fails and every question abstains.
ENV HF_HOME=/opt/hf-cache \
    FASTEMBED_CACHE_PATH=/opt/hf-cache

# Baked model cache from the builder — no network / cold-start download at runtime.
# Owner is set here, not by a later chown: chown in another layer stores every model file twice.
COPY --from=builder --chown=copilot:copilot /opt/hf-cache /opt/hf-cache

# Runtime needs embeddings (KB), postgres (plan store + pgvector retrieval), and
# crawl (admin crawl endpoint) so the DB-backed product path works in the container.
RUN pip install --no-cache-dir -e ".[embeddings,postgres,crawl]" && \
    chown -R copilot:copilot /app

USER copilot

EXPOSE 8095

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8095/healthz')"

# --workers 1: safe default because InMemoryPlanStore (DATABASE_URL unset) is
# single-process — multiple workers would each hold an independent store, breaking
# the single-use plan guarantee. With DATABASE_URL set the atomic SQL claim in
# PgPlanStore holds across workers, so this can be raised in Postgres deployments.
CMD ["uvicorn", "copilot.app:app", "--host", "0.0.0.0", "--port", "8095", "--workers", "1"]
