---
type: ops
tags: [ops, testing, pytest]
updated: 2026-07-16
status: current
sources: ["tests/conftest.py", "tests/test_app.py"]
---

# Backend Tests — App & Flows

| File | Coverage |
|------|----------|
| `conftest.py` | `FakeEmbedder` (offline hashing embedder, keyword-sharing chunks score highest, reproducible top-K) and temp KB fixtures. |
| `test_actions.py` | The action catalog (`search_products`, `get_faq_answer`, `update_profile`, `checkout`, `delete_account`), `get_action`, `_validate_args`, and `HTTPCall` construction. |
| `test_admin_crawl.py` | Service token **required even in dev** for `/v1/admin/crawl`; 401 without it. |
| `test_admin_ingest.py` | Admin token, DB-required behavior, and body validation for direct ingest. |
| `test_app.py` | Broad `TestClient` integration: healthz, uniform error shape, L1/L2/L3 flows, confirm/verify, level-downgrade rejection, auth gate, startup config guard, L3 hard-refuse outside dev mode. |
| `test_classify_model.py` | The `CLASSIFY_MODEL` model-selection seam. |
| `test_cors.py` | The `COPILOT_CORS_ORIGINS` allowlist. |

Part of [[wiki/ops/testing]].
