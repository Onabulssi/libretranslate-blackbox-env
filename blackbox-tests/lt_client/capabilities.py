"""What the server *reports* about itself, over HTTP.

This is not the spec: expected behaviour comes from the target file (`Settings.spec`).
Reported values are used to cross-check the spec (does the server say what its docs say?)
and to skip tests for features the server says are switched off.
"""
from __future__ import annotations

from dataclasses import dataclass

from .client import LTClient

UNKNOWN = -1


@dataclass(frozen=True)
class Capabilities:
    char_limit: int
    api_keys: bool
    key_required: bool
    files_translation: bool
    supported_file_formats: tuple[str, ...]
    languages: dict[str, tuple[str, ...]]

    def has_pair(self, source: str, target: str) -> bool:
        return target in self.languages.get(source, ())


def discover(client: LTClient) -> Capabilities:
    s = client.settings()
    s.raise_for_status()
    fs = s.json()
    langs = client.languages()
    langs.raise_for_status()
    char_limit = int(fs.get("charLimit", UNKNOWN))
    return Capabilities(
        char_limit=char_limit if char_limit > 0 else UNKNOWN,
        api_keys=bool(fs.get("apiKeys")),
        key_required=bool(fs.get("keyRequired")),
        files_translation=bool(fs.get("filesTranslation")),
        supported_file_formats=tuple(fs.get("supportedFilesFormat") or ()),
        languages={l["code"]: tuple(l.get("targets", ())) for l in langs.json()},
    )
