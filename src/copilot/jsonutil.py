"""Shared JSON extraction for LLM responses.

Tolerant of code fences / surrounding prose. ALWAYS returns a JSON object
(`dict`): a response that parses to a non-object (bare array/scalar) raises
`ValueError`, so callers' existing error paths handle it uniformly
(classify → outlier, evaluate → fail-open) instead of crashing downstream on a
`.get()` against a non-dict.
"""

import json
import re


def extract_json(text: str) -> dict:
    """Parse the first JSON object out of an LLM response.

    Tries a bare parse, then a ```json``` fence, then the first `{...}` span.
    Raises ValueError if nothing parses to a JSON object.
    """
    text = text.strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        obj = None
    if obj is None:
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if m:
            obj = json.loads(m.group(1))
        else:
            m = re.search(r"\{.*\}", text, re.DOTALL)
            if m:
                obj = json.loads(m.group(0))
            else:
                raise ValueError("No JSON object found")
    if not isinstance(obj, dict):
        raise ValueError("Parsed JSON is not an object")
    return obj
