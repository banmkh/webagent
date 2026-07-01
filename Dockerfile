FROM python:3.12-slim AS builder

WORKDIR /app

COPY pyproject.toml ./
COPY src/ ./src/
COPY tests/ ./tests/

RUN pip install --no-cache-dir -e ".[dev]"

RUN python -m pytest -q

FROM python:3.12-slim AS runtime

RUN useradd --no-create-home --shell /bin/false copilot

WORKDIR /app

COPY pyproject.toml ./
COPY src/ ./src/

RUN pip install --no-cache-dir -e . && \
    chown -R copilot:copilot /app

USER copilot

EXPOSE 8095

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8095/healthz')"

# --workers 1: InMemoryPlanStore is single-process only. Multiple workers would
# each hold an independent in-memory store, breaking the single-use plan guarantee.
# Replace InMemoryPlanStore with a DB-backed implementation before adding workers.
CMD ["uvicorn", "copilot.app:app", "--host", "0.0.0.0", "--port", "8095", "--workers", "1"]
