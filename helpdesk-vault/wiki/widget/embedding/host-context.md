---
type: widget
tags: [widget, embedding, security]
updated: 2026-07-16
status: current
sources: ["widget/src/host-context.ts"]
---

# Host Context Capture

`buildHostContext({ userRef? })` (`widget/src/host-context.ts:31`) produces the `HostContext` sent with every request:

```
{ page_url: location.href, session_ref: <anonId>, user_ref: userRef || <anonId> }
```

The anonymous id comes from `getOrCreateAnonId` (`widget/src/host-context.ts:15`), which reads `localStorage['__copilot_session_ref__']` inside a `try/catch` (Safari private mode throws on `localStorage` access). On any failure it falls back to a fresh, un-persisted id so the widget still works. `generateAnonId` (`:5`) uses `crypto.randomUUID()` when available, otherwise an `anon-<rand>-<ts>` string.

**The host context is an untrusted hint, not an identity.** The backend never authorizes on `user_ref` alone; all privileged actions gate on the service token and server-driven plans. See [[wiki/security/sensitivity-model]] and [[wiki/architecture/http-api]].

Back to [[wiki/widget/embedding]].
