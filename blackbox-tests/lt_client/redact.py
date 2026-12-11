"""Keep API keys out of logs and failure messages."""
from __future__ import annotations

import re

_SECRETS: set[str] = set()
_PATTERNS = [
    re.compile(r'("api_key"\s*:\s*")[^"]*(")'),
    re.compile(r"(api_key=)[^&\s\"']*()"),
]
MASK = "<redacted>"


def register_secret(*values: str | None) -> None:
    _SECRETS.update(v for v in values if v)


def redact(text: str) -> str:
    for s in sorted(_SECRETS, key=len, reverse=True):
        text = text.replace(s, MASK)
    for p in _PATTERNS:
        text = p.sub(lambda m: m.group(1) + MASK + m.group(2), text)
    return text
