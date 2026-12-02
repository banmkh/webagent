"""Bot-challenge / ClickFix detection on page text (open-web extension plan rev 2, §3.7).

A page that asks a human to prove they are human, or to run / paste a command, is never driven by
the agent: the extension pauses and hands off to the user. The client detects challenge widgets by
selector; this server-side check runs over element labels (PR1) and, from PR3, page sections — so a
snapshot that slips past the client is still refused before any LLM call.

A page that merely MENTIONS "captcha" in prose does not match.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

# A lure tells the reader to DO something ("open PowerShell", "press Win+R"). The bare words are
# everyday text: a model named Terminal-…, an airport terminal, "press Ctrl+K to search" (2026-12-03:
# the Hugging Face home page was refused as a lure because of one model name).
CHALLENGE_PHRASE_RE = re.compile(
    r"not a robot|verify you are (a )?human|confirm you.?re human|press (the )?win(dows)?\b|press (ctrl|cmd|command) ?\+ ?(v|space)\b|"
    r"paste (this|the) (command|code)|win ?\+ ?r\b|(open|launch|start|run) (the |your |a )?(powershell|terminal|command prompt)\b",
    re.IGNORECASE,
)
CHALLENGE_TITLES = ("just a moment...", "attention required!")


def text_hit(texts: Iterable[str]) -> bool:
    return any(CHALLENGE_PHRASE_RE.search(t or "") for t in texts)


def labels_hit(elements: dict[str, dict[str, Any]] | list[dict[str, Any]]) -> bool:
    """True when any element's visible text fields carry a challenge / ClickFix phrase."""
    items = elements.values() if isinstance(elements, dict) else elements
    return text_hit(
        str(el.get(field, "")) for el in items for field in ("label", "placeholder", "data_hint")
    )


def title_hit(title: str) -> bool:
    return (title or "").strip().lower() in CHALLENGE_TITLES
