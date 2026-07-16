---
type: architecture
tags: [http, lifespan, startup, plan-store, embedder]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Lifespan sequence

The `asynccontextmanager` lifespan (`src/copilot/app.py:90`) runs, in order:

1. `load_config` → `validate_config` — **fail-fast** with `RuntimeError` on an unsafe production
   config (see [[wiki/security/sensitivity-model]] and [[wiki/ops/configuration]]).
2. Emit a WARNING if no service token is set.
3. `init_shared_adapter(host_api_base_url)` — the shared HTTP execution adapter
   ([[wiki/concepts/actions-and-adapters]]).
4. Build a `FastEmbedEmbedder` and `init_knowledge_index`. If this fails it logs a WARNING, leaves
   the embedder `None`, and questions abstain rather than crash ([[wiki/knowledge/rag-pipeline]]).
5. Choose a plan store: `PgPlanStore` when `DATABASE_URL` is set (calling `ensure_schema` first,
   and logging only the exception **type** because psycopg errors can embed the DSN and
   credentials), otherwise `InMemoryPlanStore` ([[wiki/security/guardrails]]).

On shutdown it calls `close_shared_adapter`.

← Back to [[wiki/architecture/http-api]]
