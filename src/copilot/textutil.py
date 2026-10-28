"""Neutral text sanitising shared by core modules and the DOM-agent."""

import re
import unicodedata

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_FENCE = re.compile(r"<<<|>>>")
_WS = re.compile(r"[ \t\n\r\f\v   -     　﻿]+")


def normalize_label(s: str, cap: int) -> str:
    s = unicodedata.normalize("NFC", s)
    s = _CTRL.sub(" ", s)
    s = s.replace("`", "")
    s = _FENCE.sub("", s)
    s = _WS.sub(" ", s).strip(" ")
    return s[:cap].rstrip(" ")
