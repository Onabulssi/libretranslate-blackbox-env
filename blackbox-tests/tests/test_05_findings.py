"""Findings F1-F18 from the live API validation, as automated black-box tests.

The findings are listed in early-validation/API_VALIDATION.md. Each test below states what
a multi-tenant gateway needs (the expected result) and checks it through the public API.

How to read the results:

    passed   the requirement holds on this environment
    xfailed  a known defect: the finding still reproduces (marked with `known_defect`)
    XPASS    a known defect stopped reproducing; the strict marker turns this into a
             failure, so someone removes the marker and updates the finding

Findings that cannot be reproduced through this environment's public API (F3, F5, F6, F15)
are listed in PLAN.md with the reason. The tests that trip rate limits (F1, F11, F12) are
opt-in: run them with `-m ratelimit`.
"""
from __future__ import annotations

import time
import uuid

import pytest

from lt_client import assert_schema, assert_status

pytestmark = pytest.mark.findings

NEW_MINUTE = 61  # seconds to wait so a per-minute rate-limit window starts empty
BROWSER_ORIGIN = "https://client.example"


def known_defect(finding: str, what_happens: str):
    """Mark a test whose requirement the service does not meet yet."""
    return pytest.mark.xfail(strict=True, reason=f"{finding}: {what_happens}")


@pytest.fixture
def language_pair(settings) -> dict:
    return {"source": settings.source_lang, "target": settings.target_lang}


@pytest.fixture
def fresh_low_rpm_key(key_low_rpm, spec) -> str:
    """The 5-per-minute key, after waiting for its rate-limit window to empty."""
    if spec.api_keys.get("low_rpm") is None:
        pytest.skip("the low_rpm key's limit is not published")
    time.sleep(NEW_MINUTE)
    return key_low_rpm


def unique_text(length: int) -> str:
    """A text of exactly `length` characters that no earlier request has used."""
    text = f"{uuid.uuid4()} " + "the quick brown fox jumps over the lazy dog " * (length // 40 + 1)
    return text[:length]


def send_without_key(send):
    """Send a keyless request to the keys instance.

    Every keyless request from this machine shares one published budget (10 per minute per
    IP), including requests from a run a few seconds ago. A 429 here is that budget, not the
    behaviour under test, so wait for a fresh minute and send the request once more.
    """
    response = send()
    if response.status_code == 429:
        time.sleep(NEW_MINUTE)
        response = send()
    return response


# --- F1: batches must count against the key's quota ---------------------------------------

@pytest.mark.ratelimit
@pytest.mark.slow
@pytest.mark.timeout(NEW_MINUTE + 60)
@known_defect("F1", "a batch that would go over the limit is not counted at all")
def test_F1_batches_count_against_the_key_quota(keys_client, fresh_low_rpm_key, spec, language_pair):
    """A 5-per-minute key cannot get 30 texts translated in one minute by sending batches."""
    requests_per_minute = spec.api_keys["low_rpm"].requests_per_minute
    batch_size = spec.batch_limit
    if requests_per_minute < 2 or batch_size < 2:
        pytest.skip("needs a published per-key limit and batch limit of at least 2")

    first = keys_client.translate(json={"q": "one", **language_pair, "api_key": fresh_low_rpm_key})
    assert_status(first, 200)

    accepted_texts = 1
    for batch_number in range(requests_per_minute + 1):
        batch = [f"text {batch_number}.{i}" for i in range(batch_size)]
        response = keys_client.translate(json={"q": batch, **language_pair, "api_key": fresh_low_rpm_key})
        if response.status_code == 429:
            break
        assert_status(response, 200)
        accepted_texts += batch_size

    assert accepted_texts <= requests_per_minute, \
        f"{accepted_texts} texts accepted in one minute on a {requests_per_minute}-per-minute key"


# --- F2: the translation cache must not skip the key's character limit --------------------

def test_F2_cached_text_still_obeys_the_key_char_limit(keys_client, key_standard, key_char50, spec,
                                                       language_pair):
    """A text another key has just translated (and cached) is still too long for the 50-char key."""
    char50_limit = spec.api_keys["char50"].char_limit if "char50" in spec.api_keys else -1
    if char50_limit <= 0:
        pytest.skip("the char50 key's character limit is not published")
    text = unique_text(char50_limit * 2)

    cached = keys_client.translate(json={"q": text, **language_pair, "api_key": key_standard})
    assert_status(cached, 200)

    response = keys_client.translate(json={"q": text, **language_pair, "api_key": key_char50})

    assert_status(response, 400)
    assert_schema(response, "error")


# --- F4: the keys instance must not serve anonymous requests ------------------------------

@pytest.mark.timeout(NEW_MINUTE + 60)  # may wait out the keyless budget
def test_F4_keyless_request_is_refused_on_the_keys_instance(keys_client, spec, language_pair):
    """Without a key (and without the allowed Origin), the keys instance refuses the request."""
    if not spec.key_required:
        pytest.skip("the target does not publish that a key is required")

    response = send_without_key(lambda: keys_client.translate(json={"q": "Hello", **language_pair}))

    assert_status(response, (400, 401, 403))
    assert_schema(response, "error")


@pytest.mark.timeout(NEW_MINUTE + 60)  # may wait out the keyless budget
def test_F4_keyless_request_from_the_allowed_origin_is_served(keys_client, spec, language_pair):
    """The one published exception: keyless requests from the allowed Origin are served."""
    if not spec.allowed_origin:
        pytest.skip("no allowed Origin is published")

    response = send_without_key(lambda: keys_client.translate(
        json={"q": "Hello", **language_pair}, headers={"Origin": spec.allowed_origin}))

    assert_status(response, 200)


# --- F7: translated files belong to the tenant that uploaded them -------------------------

@pytest.fixture
def uploaded_file_url(keys_client, keys_capabilities, key_standard, language_pair) -> str:
    """Translate a small .txt file with the standard key; return its download URL."""
    if not keys_capabilities.files_translation or ".txt" not in keys_capabilities.supported_file_formats:
        pytest.skip("the keys instance does not translate .txt files")
    response = keys_client.translate_file(
        files={"file": ("finding-f7.txt", b"Hello world", "text/plain")},
        data={**language_pair, "api_key": key_standard},
    )
    assert_status(response, 200)
    return response.json()["translatedFileUrl"]


@known_defect("F7", "/download_file/<name> serves any file without a key")
def test_F7_translated_file_cannot_be_downloaded_without_a_key(keys_client, uploaded_file_url):
    """Someone without a key cannot download a file another tenant translated."""
    file_name = uploaded_file_url.rsplit("/", 1)[-1]

    response = keys_client.request("GET", f"/download_file/{file_name}")

    assert_status(response, (401, 403))


def test_F7_download_link_ignores_a_client_sent_host(keys_client, keys_capabilities, key_standard,
                                                     settings, language_pair):
    """A client-sent X-Forwarded-Host cannot point the download link at another server."""
    if not keys_capabilities.files_translation or ".txt" not in keys_capabilities.supported_file_formats:
        pytest.skip("the keys instance does not translate .txt files")

    response = keys_client.translate_file(
        files={"file": ("finding-f7.txt", b"Hello", "text/plain")},
        data={**language_pair, "api_key": key_standard},
        headers={"X-Forwarded-Host": "evil.example.com"},
    )

    assert_status(response, 200)
    download_url = response.json()["translatedFileUrl"]
    assert download_url.startswith(settings.keys_base_url + "/"), download_url


# --- F8: where the API key may be sent ----------------------------------------------------

@pytest.mark.parametrize("header_name, header_value", [
    ("X-API-Key", "{key}"),
    ("Authorization", "Bearer {key}"),
], ids=["X-API-Key", "Authorization-Bearer"])
@pytest.mark.timeout(NEW_MINUTE + 60)  # may wait out the keyless budget
@known_defect("F8", "a key sent in a header is ignored; the request counts as anonymous")
def test_F8_api_key_is_accepted_in_a_header(keys_client, key_standard, language_pair,
                                            header_name, header_value):
    """Clients can send their key in a header instead of in the request body."""
    headers = {header_name: header_value.format(key=key_standard)}

    response = send_without_key(lambda: keys_client.translate(json={"q": "Hello", **language_pair},
                                                              headers=headers))

    assert_status(response, 200)


@known_defect("F8", "?api_key= in the URL is accepted for form posts")
def test_F8_api_key_in_the_url_is_refused(keys_client, key_standard, language_pair):
    """A key in the URL would end up in access logs, so the service must not accept it there."""
    response = keys_client.request("POST", f"/translate?api_key={key_standard}",
                                   data={"q": "Hello", **language_pair})

    assert_status(response, (400, 401, 403))


# --- F9: metrics must not leak API keys ---------------------------------------------------

@pytest.mark.parametrize("client_name", ["open_client", "keys_client"], ids=["open", "keys"])
def test_F9_metrics_do_not_expose_api_keys(request, settings, client_name):
    """/metrics, if it answers at all, never contains an API key."""
    client = request.getfixturevalue(client_name)

    response = client.request("GET", "/metrics")

    for key in settings.secrets:
        assert key not in response.text, f"an API key appears in /metrics (status {response.status_code})"


# --- F10: bad input types are client errors, not server errors ----------------------------

@pytest.mark.parametrize("extra_fields", [
    {"q": "Hello", "alternatives": "abc"},
    {"q": 123},
    {"q": {"text": "Hello"}},
    {"q": ["Hello", 5]},
], ids=["alternatives-is-text", "q-is-number", "q-is-object", "q-list-has-number"])
@known_defect("F10", "the server crashes with a 500")
def test_F10_wrong_json_types_get_a_400(open_client, language_pair, extra_fields):
    """A field of the wrong type is the client's mistake: 400 with an error message."""
    response = open_client.translate(json={**language_pair, **extra_fields})

    assert_status(response, 400)
    assert_schema(response, "error")


@known_defect("F10", "the server crashes with a 500")
def test_F10_downloading_a_missing_file_gets_a_404(open_client):
    """Asking for a file that doesn't exist is a 404, not a crash."""
    response = open_client.request("GET", f"/download_file/{uuid.uuid4()}.txt")

    assert_status(response, 404)


# --- F11: a 429 tells the client when to retry --------------------------------------------

@pytest.mark.ratelimit
@pytest.mark.slow
@pytest.mark.timeout(NEW_MINUTE + 60)
@known_defect("F11", "429 responses carry no Retry-After header")
def test_F11_rate_limited_response_says_when_to_retry(keys_client, fresh_low_rpm_key, spec, language_pair):
    """Once a key is over its limit, the 429 carries a Retry-After header."""
    requests_per_minute = spec.api_keys["low_rpm"].requests_per_minute

    for attempt in range(requests_per_minute + 1):
        response = keys_client.translate(json={"q": f"attempt {attempt}", **language_pair,
                                               "api_key": fresh_low_rpm_key})
        if response.status_code == 429:
            break
    else:
        pytest.fail(f"no 429 after {requests_per_minute + 1} requests on a "
                    f"{requests_per_minute}-per-minute key")

    assert_schema(response, "error")
    assert response.headers.get("Retry-After"), dict(response.headers)


# --- F12: failed requests and quota (open decision) ---------------------------------------

@pytest.mark.ratelimit
@pytest.mark.slow
@pytest.mark.timeout(NEW_MINUTE + 60)
@known_defect("F12", "requests rejected with 400 still use up quota (open decision: is this wanted?)")
def test_F12_failed_requests_do_not_use_up_quota(keys_client, fresh_low_rpm_key, spec, language_pair):
    """After as many rejected requests as the key's limit, a valid request still goes through."""
    requests_per_minute = spec.api_keys["low_rpm"].requests_per_minute
    missing_source = {"q": "Hello", "target": language_pair["target"], "api_key": fresh_low_rpm_key}

    for _ in range(requests_per_minute):
        assert_status(keys_client.translate(json=missing_source), 400)

    response = keys_client.translate(json={"q": "Hello", **language_pair, "api_key": fresh_low_rpm_key})

    assert_status(response, 200)


# --- F13: the character limit is per text (published behaviour) ---------------------------

def test_F13_char_limit_applies_to_each_text_not_the_whole_batch(open_client, spec, language_pair):
    """A batch whose texts are each under the limit is accepted, even if the total is over it."""
    if spec.char_limit <= 0 or spec.batch_limit < 2:
        pytest.skip("char limit or batch limit not published")
    text_length = spec.char_limit * 4 // 5
    batch = [unique_text(text_length) for _ in range(2)]  # together they are over the limit

    response = open_client.translate(json={"q": batch, **language_pair})

    assert_status(response, 200)


def test_F13_one_text_at_the_char_limit_is_accepted(open_client, spec, language_pair):
    """A single text of exactly the published limit is accepted."""
    if spec.char_limit <= 0:
        pytest.skip("char limit not published")

    response = open_client.translate(json={"q": unique_text(spec.char_limit), **language_pair})

    assert_status(response, 200)


def test_F13_one_text_over_the_char_limit_is_refused(open_client, spec, language_pair):
    """A single text one character over the published limit is refused with a 400."""
    if spec.char_limit <= 0:
        pytest.skip("char limit not published")

    response = open_client.translate(json={"q": unique_text(spec.char_limit + 1), **language_pair})

    assert_status(response, 400)
    assert_schema(response, "error")


# --- F14: request bodies have a size limit ------------------------------------------------

@known_defect("F14", "a 2 MB JSON body is accepted and parsed")
def test_F14_oversized_request_body_is_refused(open_client, language_pair):
    """A 2 MB request body is refused with 413 before the server parses it."""
    response = open_client.translate(json={"q": "Hello", **language_pair, "padding": "x" * 2_000_000})

    assert_status(response, 413)


# --- F16: errors look the same everywhere -------------------------------------------------

@pytest.mark.parametrize("method, path, expected_status", [
    ("GET", "/no-such-endpoint", 404),
    ("GET", "/translate", 405),
], ids=["404-unknown-path", "405-wrong-method"])
@known_defect("F16", "404 and 405 come back as HTML pages")
def test_F16_routing_errors_use_the_json_error_format(open_client, method, path, expected_status):
    """Routing errors use the same JSON error envelope as every other API error."""
    response = open_client.request(method, path)

    assert_status(response, expected_status)
    assert_schema(response, "error")


@pytest.mark.timeout(NEW_MINUTE + 60)  # may wait out the keyless budget
@known_defect("F16", "a missing API key is answered with 400, not 401")
def test_F16_missing_api_key_is_a_401(keys_client, spec, language_pair):
    """'You need a key' is an authentication error: 401."""
    if not spec.key_required:
        pytest.skip("the target does not publish that a key is required")

    response = send_without_key(lambda: keys_client.translate(json={"q": "Hello", **language_pair}))

    assert_status(response, 401)


# --- F17: CORS headers browsers accept ----------------------------------------------------

@known_defect("F17", "Access-Control-Allow-Origin: * is sent together with Allow-Credentials: true")
def test_F17_wildcard_origin_is_not_combined_with_credentials(open_client, language_pair):
    """Browsers reject Allow-Origin * together with Allow-Credentials true."""
    response = open_client.translate(json={"q": "Hello", **language_pair},
                                     headers={"Origin": BROWSER_ORIGIN})

    assert_status(response, 200)
    allow_origin = response.headers.get("Access-Control-Allow-Origin")
    allow_credentials = response.headers.get("Access-Control-Allow-Credentials", "").lower()
    assert not (allow_origin == "*" and allow_credentials == "true"), dict(response.headers)


@known_defect("F17", "the preflight does not allow the X-API-Key header")
def test_F17_preflight_allows_an_api_key_header(open_client):
    """A browser may send the key in an X-API-Key header, so the preflight must allow it."""
    response = open_client.request("OPTIONS", "/translate", headers={
        "Origin": BROWSER_ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type, X-API-Key",
    })

    assert_status(response, (200, 204))
    allowed_headers = response.headers.get("Access-Control-Allow-Headers", "").lower()
    assert "x-api-key" in allowed_headers, dict(response.headers)


# --- F18: unsupported body types are named as such ----------------------------------------

@known_defect("F18", "a text/plain body is ignored and the error says 'missing q parameter'")
def test_F18_unsupported_content_type_gets_a_415(open_client):
    """A body that is neither JSON nor a form is refused as an unsupported media type."""
    response = open_client.raw("POST", "/translate", data="q=Hello&source=en&target=fr",
                               headers={"Content-Type": "text/plain"})

    assert_status(response, 415)
