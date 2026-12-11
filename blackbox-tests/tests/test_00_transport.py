"""Phase 0: transport. HTTPS only, certificates really checked, sane TLS, CORS, JSON."""
from __future__ import annotations

import os
import socket
import ssl
import subprocess
import sys
import warnings
from urllib.parse import urlsplit

import pytest
import requests

from lt_client import ConfigError, LTClient, assert_schema, assert_status, load_settings
from lt_client.assertions import assert_json_content_type
from lt_client.config import SUITE_ROOT

pytestmark = pytest.mark.transport


@pytest.fixture(params=["open_client", "keys_client"], ids=["open", "keys"])
def any_client(request) -> LTClient:
    """Every configured instance (skips the ones whose URL isn't set)."""
    return request.getfixturevalue(request.param)


def _host_port(base_url: str) -> tuple[str, int]:
    parts = urlsplit(base_url)
    return parts.hostname, parts.port or 443


# --- T0-01 --------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["http://localhost:8443", "ftp://localhost:8443", "localhost:8443"])
def test_T0_01_non_https_base_url_is_rejected(value):
    with pytest.raises(ConfigError, match="must be https://"):
        load_settings({"LT_BASE_URL": value}, env_file=None)


@pytest.mark.parametrize("toml, message", [
    ('[urls]\nopen = "http://localhost:8443"\n', "must be https://"),
    ('name = "no-urls"\n', "is required"),
    ('[urls\n', "not valid TOML"),
])
def test_T0_01_bad_target_file_is_rejected(tmp_path, toml, message):
    target = tmp_path / "t.toml"
    target.write_text(toml, encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_settings({"LT_TARGET": str(target)}, env_file=None)


def test_T0_01_suite_refuses_to_start_on_http():
    """End to end: a real pytest run with an http:// URL stops before collecting anything."""
    env = {**os.environ, "LT_BASE_URL": "http://localhost:8443"}
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "tests/test_00_transport.py"],
        cwd=SUITE_ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    output = res.stdout + res.stderr
    assert res.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert "LT_BASE_URL must be https://" in output, output


# --- T0-02 --------------------------------------------------------------------------

def test_T0_02_health_over_https(any_client):
    resp = any_client.health()
    assert_status(resp, 200)
    assert_schema(resp, "health")


# --- T0-03 --------------------------------------------------------------------------

def test_T0_03_certificate_is_really_checked(settings, open_client):
    if not settings.tls_verify:
        pytest.skip("LT_TLS_VERIFY=false")
    if not settings.ca_bundle:
        pytest.skip("target uses a publicly trusted certificate (no LT_CA_BUNDLE)")
    url = open_client.url("/health")
    # Without our CA the same request must fail the handshake...
    with pytest.raises(requests.exceptions.SSLError):
        requests.get(url, verify=True, timeout=settings.timeout)
    # ...and that failure must be about trust, not reachability.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert requests.get(url, verify=False, timeout=settings.timeout).status_code == 200


# --- T0-04 --------------------------------------------------------------------------

def test_T0_04_plain_http_on_https_port_is_not_served(settings):
    plain = "http://" + settings.base_url.split("://", 1)[1] + "/health"
    try:
        resp = requests.get(plain, timeout=settings.timeout)
    except requests.exceptions.ConnectionError:
        return  # refused outright: fine
    assert resp.status_code != 200, f"plain HTTP was served: {resp.status_code} {resp.text[:200]}"


# --- T0-05 --------------------------------------------------------------------------

def _handshake(host: str, port: int, ctx: ssl.SSLContext, timeout: float) -> str:
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            return tls.version()


def test_T0_05_negotiates_tls12_or_newer(settings):
    host, port = _host_port(settings.base_url)
    if settings.tls_verify:
        ctx = ssl.create_default_context(cafile=str(settings.ca_bundle) if settings.ca_bundle else None)
    else:
        ctx = ssl._create_unverified_context()
    version = _handshake(host, port, ctx, settings.timeout)
    assert version in ("TLSv1.2", "TLSv1.3"), version


@pytest.mark.parametrize("legacy", ["TLSv1", "TLSv1_1"])
def test_T0_05_legacy_tls_is_refused(settings, legacy):
    host, port = _host_port(settings.base_url)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # only the protocol version matters here
        version = getattr(ssl.TLSVersion, legacy)
        try:
            ctx.minimum_version = version
            ctx.maximum_version = version
            ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
        except (ValueError, ssl.SSLError) as e:
            pytest.skip(f"this client's OpenSSL cannot offer {legacy}: {e}")
        try:
            got = _handshake(host, port, ctx, settings.timeout)
        except ssl.SSLError as e:
            msg = str(e)
            if "ALERT_PROTOCOL_VERSION" in msg.upper():
                return  # the server sent a protocol_version alert: refused, as required
            if "NO_PROTOCOLS_AVAILABLE" in msg.upper():
                pytest.skip(f"this client's OpenSSL refused to offer {legacy} itself: {e}")
            pytest.fail(f"{legacy} handshake failed for an unexpected reason: {e}")
        except (ConnectionResetError, ConnectionAbortedError):
            return  # some servers just drop the connection: also a refusal
    pytest.fail(f"server accepted a {legacy} handshake (negotiated {got})")


# --- T0-06 --------------------------------------------------------------------------

def test_T0_06_cors_preflight_on_translate(open_client):
    resp = open_client.request("OPTIONS", "/translate", headers={
        "Origin": "https://client.example",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type",
    })
    assert_status(resp, (200, 204))
    h = resp.headers
    assert h.get("Access-Control-Allow-Origin"), dict(h)
    assert "POST" in h.get("Access-Control-Allow-Methods", ""), dict(h)
    assert "content-type" in h.get("Access-Control-Allow-Headers", "").lower(), dict(h)


def test_T0_06_cors_header_on_actual_response(open_client, settings):
    resp = open_client.translate(
        json={"q": "Hello", "source": settings.source_lang, "target": settings.target_lang},
        headers={"Origin": "https://client.example"},
    )
    assert_status(resp, 200)
    assert resp.headers.get("Access-Control-Allow-Origin"), dict(resp.headers)


# --- T0-07 --------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/health", "/languages", "/frontend/settings"])
def test_T0_07_json_content_type(any_client, path):
    resp = any_client.request("GET", path)
    assert_status(resp, 200)
    assert_json_content_type(resp)
