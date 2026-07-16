---
type: architecture
tags: [http, pydantic, request-models]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Request models

Pydantic models (`src/copilot/app.py:177`+):

- **`HostContextModel`** — `session_ref` / `user_ref` / `page_url`, all defaulting to `""`.
- **`ChatRequest`** — `message` + `host_context`.
- **`ConfirmRequest`** — `host_context` + `code=""` (the second-factor code for L3).
- **`CrawlRequest`** — `base_url`, `include_paths=[]`, `exclude_paths=[]` (exclude wins; an empty
  include means "everywhere"), `use_default_scopes=True`, `force=False`.
- **`IngestDocument`** — `url`, `title=""`, `content`, `content_format="text"`.
- **`IngestRequest`** — `site=""` (derived from the first document's host when empty), `documents`.

← Back to [[wiki/architecture/http-api]]
