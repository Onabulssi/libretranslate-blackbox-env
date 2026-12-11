"""Assertions on status, headers and JSON shape. Never on translated text."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import requests
from jsonschema import Draft202012Validator

from .redact import redact

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"
BODY_EXCERPT = 600


@lru_cache(maxsize=None)
def validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / f"{name}.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def describe(resp: requests.Response) -> str:
    """One readable, redacted block about a response, for failure messages."""
    req = resp.request
    body = resp.text
    if len(body) > BODY_EXCERPT:
        body = body[:BODY_EXCERPT] + f"... ({len(resp.text)} chars)"
    return redact(
        f"{req.method} {req.path_url} -> {resp.status_code}\n"
        f"  Content-Type: {resp.headers.get('Content-Type')}\n"
        f"  Body: {body}"
    )


def assert_status(resp: requests.Response, expected: int | Iterable[int]) -> None:
    allowed = {expected} if isinstance(expected, int) else set(expected)
    assert resp.status_code in allowed, f"expected status {sorted(allowed)}\n{describe(resp)}"


def assert_json_content_type(resp: requests.Response) -> None:
    ctype = resp.headers.get("Content-Type", "")
    assert ctype.split(";")[0].strip().lower() == "application/json", \
        f"expected Content-Type application/json\n{describe(resp)}"


def assert_schema(resp: requests.Response, name: str) -> object:
    """Check Content-Type and validate the body against schemas/<name>.json. Returns the body."""
    assert_json_content_type(resp)
    try:
        body = resp.json()
    except ValueError:
        raise AssertionError(f"body is not valid JSON\n{describe(resp)}") from None
    errors = sorted(validator(name).iter_errors(body), key=lambda e: list(e.path))
    if errors:
        lines = [f"  at /{'/'.join(map(str, e.path))}: {e.message}" for e in errors[:5]]
        raise AssertionError(f"response does not match schema {name!r}:\n" + "\n".join(lines)
                             + f"\n{describe(resp)}")
    return body


def check_response(resp: requests.Response, api: bool = True) -> None:
    """Invariants that hold for every response to every input (PLAN.md §6)."""
    assert resp.status_code < 500, f"server error for client input\n{describe(resp)}"
    if api:
        assert_json_content_type(resp)
    if resp.status_code >= 400:
        assert_schema(resp, "error")
