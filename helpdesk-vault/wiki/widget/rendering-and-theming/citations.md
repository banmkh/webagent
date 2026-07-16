---
type: widget
tags: [widget, rendering]
updated: 2026-07-16
status: current
sources: ["widget/src/messages.tsx"]
---

# Citations

`CitationLink` (`widget/src/messages.tsx:6`): the label is `title ?? source ?? url ?? '(source)'`. It renders an anchor **only if** `safeHref(url)` is non-null; otherwise it renders the label as plain text. Anchors get `target="_blank" rel="noopener noreferrer"`.

`dedupeCitations` (`widget/src/messages.tsx:21`): first-occurrence-wins keyed by `source`; citations with no `source` are always kept. This collapses repeated citations of the same KB document to one link while preserving distinct anonymous sources.

Link safety comes from [[wiki/widget/rendering-and-theming/url-and-color-allowlists]]. Back to [[wiki/widget/rendering-and-theming]].
