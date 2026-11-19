FROM python:3.12-slim AS builder

WORKDIR /app

# HF_HOME is where fastembed caches the downloaded ONNX model.
ENV HF_HOME=/opt/hf-cache

# Bake the ONNX embedding model BEFORE copying any source, so this layer (and
# the pip layer above it) survives code edits — otherwise every source change
# re-downloads the model and a HuggingFace outage blocks the whole test gate.
# Keep the fastembed pin in sync with pyproject's [embeddings] extra and the
# model name in sync with the config.py EMBED_MODEL default.
RUN pip install --no-cache-dir fastembed==0.7.3
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
# Multilingual model used by Vietnamese deployments (EMBED_MODEL=intfloat/multilingual-e5-small,
# see wiki/knowledge/rag-pipeline/vietnamese-retrieval) — baked too so the server needs no download.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('intfloat/multilingual-e5-small')"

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

RUN useradd --no-create-home --shell /bin/false copilot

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
ENV HF_HOME=/opt/hf-cache

# Baked model cache from the builder — no network / cold-start download at runtime.
COPY --from=builder /opt/hf-cache /opt/hf-cache

# Runtime needs embeddings (KB), postgres (plan store + pgvector retrieval), and
# crawl (admin crawl endpoint) so the DB-backed product path works in the container.
RUN pip install --no-cache-dir -e ".[embeddings,postgres,crawl]" && \
    chown -R copilot:copilot /app /opt/hf-cache

USER copilot

EXPOSE 8095

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8095/healthz')"

# --workers 1: safe default because InMemoryPlanStore (DATABASE_URL unset) is
# single-process — multiple workers would each hold an independent store, breaking
# the single-use plan guarantee. With DATABASE_URL set the atomic SQL claim in
# PgPlanStore holds across workers, so this can be raised in Postgres deployments.
CMD ["uvicorn", "copilot.app:app", "--host", "0.0.0.0", "--port", "8095", "--workers", "1"]
