---
type: widget
tags: [widget, embedding]
updated: 2026-07-16
status: current
sources: ["widget/src/auto-core.ts"]
---

# Reading Config from the Script Tag

`readConfigFromScript` (`widget/src/auto-core.ts:30`) reads these `data-*` attributes from the script element:

| Attribute | Required | Purpose |
|-----------|----------|---------|
| `data-api-base` | yes | Backend base URL for the `ApiClient` |
| `data-service-token` | no | Bearer token (see [[wiki/widget/embedding/token-caveat]]) |
| `data-user-ref` | no | Known host user id, feeds `host_context.user_ref` |
| `data-accent` | no | Accent color, validated by `safeColor` |
| `data-position` | no | Widget corner |
| `data-title` | no | Header title |

If `data-api-base` is missing the function returns `null` silently for a bare tag, but logs `console.error` if *other* `copilot` `data-*` attributes are present — the operator clearly intended to configure the widget but forgot the required field.

Consumed by [[wiki/widget/embedding/auto-mount]]. Back to [[wiki/widget/embedding]].
