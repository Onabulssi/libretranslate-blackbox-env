"""Thin HTTP client for a running LibreTranslate instance.

Deliberately dumb: no retries (they would hide 429s and 5xx), no response parsing,
no knowledge of LibreTranslate internals. Every call returns the raw `requests.Response`.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter

from .redact import redact

log = logging.getLogger("lt_client")

USER_AGENT = "lt-blackbox-tests/0.1"


class LTClient:
    def __init__(self, base_url: str, verify: bool | str = True, timeout: float = 30.0,
                 accept_language: str = "en"):
        self.base_url = base_url.rstrip("/")
        self.verify = verify
        self.timeout = timeout
        self.session = requests.Session()
        adapter = HTTPAdapter(max_retries=0)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Language": accept_language,
        })

    def url(self, path: str) -> str:
        return self.base_url + "/" + path.lstrip("/")

    def request(self, method: str, path: str, **kw: Any) -> requests.Response:
        kw.setdefault("timeout", self.timeout)
        kw.setdefault("verify", self.verify)
        start = time.perf_counter()
        resp = self.session.request(method, self.url(path), **kw)
        ms = (time.perf_counter() - start) * 1000
        log.info("%s %s -> %s (%.0f ms)", method, redact(resp.request.path_url), resp.status_code, ms)
        return resp

    # --- endpoints -------------------------------------------------------------------
    def health(self, **kw: Any) -> requests.Response:
        return self.request("GET", "/health", **kw)

    def languages(self, **kw: Any) -> requests.Response:
        return self.request("GET", "/languages", **kw)

    def settings(self, **kw: Any) -> requests.Response:
        return self.request("GET", "/frontend/settings", **kw)

    def spec(self, **kw: Any) -> requests.Response:
        return self.request("GET", "/spec", **kw)

    def translate(self, json: Any = None, form: dict | None = None, **kw: Any) -> requests.Response:
        """POST /translate as JSON (`json=`) or form-encoded (`form=`)."""
        if form is not None:
            return self.request("POST", "/translate", data=form, **kw)
        return self.request("POST", "/translate", json=json, **kw)

    def detect(self, json: Any = None, form: dict | None = None, **kw: Any) -> requests.Response:
        if form is not None:
            return self.request("POST", "/detect", data=form, **kw)
        return self.request("POST", "/detect", json=json, **kw)

    def translate_file(self, files: dict, data: dict, **kw: Any) -> requests.Response:
        return self.request("POST", "/translate_file", files=files, data=data, **kw)

    def raw(self, method: str, path: str, data: bytes | str | None = None,
            headers: dict | None = None, **kw: Any) -> requests.Response:
        """Send exactly these bytes and headers, e.g. malformed JSON or a wrong Content-Type."""
        return self.request(method, path, data=data, headers=headers or {}, **kw)

    def close(self) -> None:
        self.session.close()
