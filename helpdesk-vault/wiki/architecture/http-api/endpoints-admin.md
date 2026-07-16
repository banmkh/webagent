---
type: architecture
tags: [http, fastapi, endpoints, admin, dashboard, observability]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Admin & dashboard endpoints

Admin-token surface for crawl / ingest / observability (`src/copilot/app.py`):

| Method | Path | Auth | Behavior |
|---|---|---|---|
| POST | `/v1/admin/crawl` | admin | Crawl a site into the index (`app.py:379`). |
| POST | `/v1/admin/ingest` | admin | Ingest supplied docs, no fetch (`app.py:467`). |
| GET | `/dashboard` | **public HTML** | Observability dashboard page (`app.py:550`). |
| GET | `/v1/admin/overview` | admin | Observability summary (`app.py:556`). |
| GET | `/v1/admin/runs` | admin | Crawl-run listing. |
| GET | `/v1/admin/plans` | admin | Staged/claimed plan listing. |
| GET | `/v1/admin/sites/{id}/documents` | admin | Documents for a site. |
| GET | `/v1/admin/documents/{id}` | admin | A single document. |

> The `/dashboard` **HTML page** is public, but every data call the page makes hits an
> `/v1/admin/*` endpoint carrying the admin token — the page shell is not sensitive, the data is.

← Back to [[wiki/architecture/http-api]]
