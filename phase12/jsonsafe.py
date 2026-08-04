"""Tolerant JSON extraction for model output. Shared by every Phase 12 stage.

WHY THIS EXISTS
---------------
§24 assumes a cheap free-tier model, and cheap models produce JSON that is
*almost* valid. Measured on the very first enrichment batch
(llama-3.1-8b-instant, temperature 0, 8 rows): a well-formed object with a
single trailing comma before the closing bracket —

    ..., "search_terms": ["poha", "flattened rice"]},
    ]}

`json.loads` rejects that outright, so the batch scored zero usable rows and
silently degraded all eight leaves to the deterministic fallback. The content
was fine; the punctuation was not.

The existing phases each carry their own `re.search(r"\\{.*\\}", ...)` +
`json.loads` pair (phase6/chat.py, phase7/live_suggest.py). Those are on
low-volume paths where a dropped turn is cheap, so they are left alone. Phase
12 asks the model for structure on nearly every turn, which makes the failure
rate matter, so it gets one repair pass instead.

WHAT IT WILL NOT DO
-------------------
Repair meaning. It removes trailing commas, strips code fences, and closes
brackets the model left open at a truncation point. It never guesses a value,
never invents a key, and returns None rather than something half-read — a
caller that gets None falls back, which is always a defined path here.
"""

from __future__ import annotations

import json
import re

_FENCE = re.compile(r"```(?:json)?\s*|\s*```")
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")


def _balance(s: str) -> str:
    """Close brackets left open by a max_tokens truncation.

    Only ever APPENDS closers, and only ones that are actually outstanding.
    Quote state is tracked so a brace inside a string value is not counted.
    """
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in s:
        if esc:
            esc = False
            continue
        if ch == "\\":
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch in "{[":
            stack.append(ch)
        elif ch == "}" and stack and stack[-1] == "{":
            stack.pop()
        elif ch == "]" and stack and stack[-1] == "[":
            stack.pop()
    if in_str:
        s += '"'
    return s + "".join("}" if c == "{" else "]" for c in reversed(stack))


def loads(content: str | None) -> dict | None:
    """Best-effort object extraction. Returns a dict, or None.

    Deliberately returns only dicts: every Phase 12 schema is an object at the
    top level, so a bare list or scalar is a misread response, not a partial
    success.
    """
    if not content:
        return None
    text = _FENCE.sub("", content).strip()

    start = text.find("{")
    if start == -1:
        return None
    # Last closing brace, so a model that appends prose after the JSON is
    # handled; if it truncated mid-object there is no closer and _balance
    # supplies one.
    end = text.rfind("}")
    body = text[start:end + 1] if end > start else text[start:]

    for candidate in (body,
                      _TRAILING_COMMA.sub(r"\1", body),
                      _TRAILING_COMMA.sub(r"\1", _balance(body))):
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None
