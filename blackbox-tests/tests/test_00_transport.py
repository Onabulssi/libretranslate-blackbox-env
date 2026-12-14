"""Phase 0: transport checks.

These tests are about *how* the service is reached, never about what it translates:

    T0-01  the suite refuses to run against anything that is not https://
    T0-02  /health answers over HTTPS on every instance
    T0-03  the TLS certificate is really verified
    T0-04  plain HTTP is not served on the HTTPS port
    T0-05  TLS 1.2 and 1.3 are accepted, older versions are not
    T0-06  browsers get the CORS headers they need
    T0-07  API responses are JSON

The IDs match the Phase 0 table in PLAN.md.
"""
from __future__ import annotations

import socket
import ssl
import warnings
from urllib.parse import urlsplit

import pytest
import requests

from lt_client import ConfigError, LTClient, assert_schema, assert_status, load_settings
from lt_client.assertions import assert_json_content_type

pytestmark = pytest.mark.transport

BROWSER_ORIGIN = "https://client.example"


@pytest.fixture(params=["open_client", "keys_client"], ids=["open", "keys"])
def any_client(request) -> LTClient:
    """Runs the test once per instance: the open one and the one that needs API keys."""
    return request.getfixturevalue(request.param)


# --- Helpers ----------------------------------------------------------------------------

def host_and_port(base_url: str) -> tuple[str, int]:
    parts = urlsplit(base_url)
    return parts.hostname, parts.port or 443


def negotiated_tls_version(host: str, port: int, context: ssl.SSLContext, timeout: float) -> str:
    """Open a TLS connection and return the protocol version both sides agreed on."""
    with socket.create_connection((host, port), timeout=timeout) as connection:
        with context.wrap_socket(connection, server_hostname=host) as tls_connection:
            return tls_connection.version()


def context_offering_only(version_name: str) -> ssl.SSLContext:
    """A client TLS context that offers exactly one protocol version, e.g. "TLSv1".

    Certificates are not checked: only the protocol version matters for these tests.
    Skips the test if this machine's OpenSSL cannot offer that version at all.
    """
    version = getattr(ssl.TLSVersion, version_name)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)  # legacy versions are deprecated
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        try:
            context.minimum_version = version
            context.maximum_version = version
            context.set_ciphers("DEFAULT:@SECLEVEL=0")
        except (ValueError, ssl.SSLError) as error:
            pytest.skip(f"this machine's OpenSSL cannot offer {version_name}: {error}")
    return context


# --- T0-01: the suite only runs against https:// ------------------------------------------

@pytest.mark.parametrize("base_url", [
    "http://localhost:8443",
    "ftp://localhost:8443",
    "localhost:8443",
], ids=["http", "ftp", "no-scheme"])
def test_T0_01_non_https_base_url_is_rejected(base_url):
    """A base URL that is not https:// stops the suite before any request is sent."""
    with pytest.raises(ConfigError, match="must be https://"):
        load_settings({"LT_BASE_URL": base_url}, env_file=None)


def test_T0_01_base_url_without_host_is_rejected():
    """https:// with no host name is not a usable address either."""
    with pytest.raises(ConfigError, match="has no host"):
        load_settings({"LT_BASE_URL": "https://"}, env_file=None)


@pytest.mark.parametrize("target_file_text, expected_error", [
    ('[urls]\nopen = "http://localhost:8443"\n', "must be https://"),
    ('name = "no-urls"\n', "is required"),
    ('[urls\n', "not valid TOML"),
], ids=["http-url", "missing-url", "broken-toml"])
def test_T0_01_bad_target_file_is_rejected(tmp_path, target_file_text, expected_error):
    """A target file with a bad or missing URL, or broken TOML, gives a clear error."""
    target_file = tmp_path / "target.toml"
    target_file.write_text(target_file_text, encoding="utf-8")

    with pytest.raises(ConfigError, match=expected_error):
        load_settings({"LT_TARGET": str(target_file)}, env_file=None)


# --- T0-02: /health over HTTPS ------------------------------------------------------------

def test_T0_02_health_answers_over_https(any_client):
    """GET /health returns 200 and {"status": "ok"} over a verified HTTPS connection."""
    response = any_client.health()

    assert_status(response, 200)
    assert_schema(response, "health")


# --- T0-03: the certificate is really checked ---------------------------------------------

def test_T0_03_certificate_is_really_checked(settings, open_client):
    """Without our CA certificate the connection must fail, and only because of trust."""
    if not settings.tls_verify:
        pytest.skip("LT_TLS_VERIFY=false")
    if not settings.ca_bundle:
        pytest.skip("target uses a publicly trusted certificate (no LT_CA_BUNDLE)")
    health_url = open_client.url("/health")

    # With only the system trust store, the handshake must be rejected...
    with pytest.raises(requests.exceptions.SSLError):
        requests.get(health_url, verify=True, timeout=settings.timeout)

    # ...while the same request with checks switched off works, so the server is reachable.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # requests warns about verify=False
        unverified = requests.get(health_url, verify=False, timeout=settings.timeout)
    assert unverified.status_code == 200


# --- T0-04: no plain HTTP -----------------------------------------------------------------

def test_T0_04_plain_http_is_not_served_on_the_https_port(settings):
    """Plain HTTP sent to the HTTPS port must not get a normal answer."""
    plain_http_url = settings.base_url.replace("https://", "http://", 1) + "/health"

    try:
        response = requests.get(plain_http_url, timeout=settings.timeout)
    except requests.exceptions.ConnectionError:
        return  # The connection was refused outright, which is fine.

    assert response.status_code != 200, \
        f"plain HTTP was served: {response.status_code} {response.text[:200]}"


# --- T0-05: TLS 1.2 or newer only ---------------------------------------------------------

def test_T0_05_negotiates_tls_1_2_or_newer(settings):
    """A normal client ends up on TLS 1.2 or TLS 1.3."""
    host, port = host_and_port(settings.base_url)
    if settings.tls_verify:
        ca_file = str(settings.ca_bundle) if settings.ca_bundle else None
        context = ssl.create_default_context(cafile=ca_file)
    else:
        context = ssl._create_unverified_context()

    version = negotiated_tls_version(host, port, context, settings.timeout)

    assert version in ("TLSv1.2", "TLSv1.3"), f"negotiated {version}"


def test_T0_05_tls_1_2_is_accepted(settings):
    """A client that can only speak TLS 1.2 still gets in (the service promises 1.2 and 1.3)."""
    host, port = host_and_port(settings.base_url)
    context = context_offering_only("TLSv1_2")

    version = negotiated_tls_version(host, port, context, settings.timeout)

    assert version == "TLSv1.2", f"negotiated {version}"


@pytest.mark.parametrize("legacy_version", ["TLSv1", "TLSv1_1"], ids=["TLS1.0", "TLS1.1"])
def test_T0_05_legacy_tls_is_refused(settings, legacy_version):
    """A client that offers only TLS 1.0 or 1.1 is turned away."""
    host, port = host_and_port(settings.base_url)
    context = context_offering_only(legacy_version)

    try:
        negotiated = negotiated_tls_version(host, port, context, settings.timeout)
    except ssl.SSLError as error:
        reason = str(error).upper()
        if "ALERT_PROTOCOL_VERSION" in reason:
            return  # The server answered with a protocol_version alert: refused, as required.
        if "NO_PROTOCOLS_AVAILABLE" in reason:
            pytest.skip(f"this machine's OpenSSL would not offer {legacy_version}: {error}")
        pytest.fail(f"{legacy_version} handshake failed for an unexpected reason: {error}")
    except (ConnectionResetError, ConnectionAbortedError):
        return  # Some servers simply drop the connection: also a refusal.

    pytest.fail(f"the server accepted {legacy_version} (negotiated {negotiated})")


# --- T0-06: CORS for browser clients ------------------------------------------------------

def test_T0_06_cors_preflight_allows_post_with_json(open_client):
    """A browser's preflight for a JSON POST to /translate is allowed."""
    response = open_client.request("OPTIONS", "/translate", headers={
        "Origin": BROWSER_ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type",
    })

    assert_status(response, (200, 204))
    headers = response.headers
    assert headers.get("Access-Control-Allow-Origin"), dict(headers)
    assert "POST" in headers.get("Access-Control-Allow-Methods", ""), dict(headers)
    assert "content-type" in headers.get("Access-Control-Allow-Headers", "").lower(), dict(headers)


def test_T0_06_cors_header_on_a_real_translation(open_client, settings):
    """A real POST /translate from a browser origin carries Access-Control-Allow-Origin."""
    response = open_client.translate(
        json={"q": "Hello", "source": settings.source_lang, "target": settings.target_lang},
        headers={"Origin": BROWSER_ORIGIN},
    )

    assert_status(response, 200)
    assert response.headers.get("Access-Control-Allow-Origin"), dict(response.headers)


# --- T0-07: JSON responses ----------------------------------------------------------------

@pytest.mark.parametrize("path", ["/health", "/languages", "/frontend/settings"])
def test_T0_07_api_responds_with_json(any_client, path):
    """API routes answer with Content-Type: application/json."""
    response = any_client.request("GET", path)

    assert_status(response, 200)
    assert_json_content_type(response)
