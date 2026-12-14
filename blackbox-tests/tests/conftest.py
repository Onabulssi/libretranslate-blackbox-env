"""Shared fixtures for every test file.

The configuration is checked once, before any test is collected: a bad setting stops the
run with one clear message instead of making every test fail.
"""
from __future__ import annotations

import warnings

import pytest

from lt_client import ConfigError, LTClient, Settings, discover, load_settings
from lt_client.redact import register_secret

_SETTINGS = pytest.StashKey[Settings]()


# --- Run setup ----------------------------------------------------------------------------

def pytest_configure(config: pytest.Config) -> None:
    """Load and check the settings, and make sure API keys never show up in output."""
    try:
        settings = load_settings()
    except ConfigError as error:
        raise pytest.UsageError(f"configuration: {error}") from None

    register_secret(*settings.secrets)
    if not settings.tls_verify:
        warnings.warn("LT_TLS_VERIFY=false: TLS certificates are NOT being checked", stacklevel=1)
    config.stash[_SETTINGS] = settings


def pytest_report_header(config: pytest.Config) -> list[str]:
    """Show what the run is pointed at, at the top of the pytest output."""
    settings = config.stash[_SETTINGS]

    if not settings.tls_verify:
        tls_mode = "OFF"
    elif settings.ca_bundle:
        tls_mode = f"CA bundle {settings.ca_bundle}"
    else:
        tls_mode = "system trust store"

    keys = {
        "standard": settings.key_standard,
        "low_rpm": settings.key_low_rpm,
        "char50": settings.key_char50,
    }
    keys_set = ", ".join(name for name, value in keys.items() if value) or "none"

    return [
        f"target: {settings.target}   LT_BASE_URL: {settings.base_url}",
        f"LT_KEYS_BASE_URL: {settings.keys_base_url or '-'}   "
        f"LT_FLOOD_BASE_URL: {settings.flood_base_url or '-'}",
        f"TLS verify: {tls_mode}   pair: {settings.source_lang}->{settings.target_lang}   "
        f"keys: {keys_set}",
    ]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Flood tests ban the runner's IP address, so they only run when explicitly allowed."""
    if config.stash[_SETTINGS].allow_destructive:
        return
    skip_flood = pytest.mark.skip(reason="flood tests ban the runner IP; set LT_ALLOW_DESTRUCTIVE=true")
    for item in items:
        if "flood" in item.keywords:
            item.add_marker(skip_flood)


# --- Settings and HTTP clients ------------------------------------------------------------

@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    return pytestconfig.stash[_SETTINGS]


def _client_or_skip(settings: Settings, base_url: str | None, variable_name: str):
    """Yield a client for base_url, or skip the test when that URL isn't configured."""
    if not base_url:
        pytest.skip(f"{variable_name} not set")
    client = LTClient(base_url, verify=settings.verify, timeout=settings.timeout)
    yield client
    client.close()


@pytest.fixture(scope="session")
def open_client(settings: Settings):
    """Client for LT_BASE_URL: the main instance, no API key needed."""
    yield from _client_or_skip(settings, settings.base_url, "LT_BASE_URL")


@pytest.fixture(scope="session")
def keys_client(settings: Settings):
    """Client for LT_KEYS_BASE_URL: the instance that requires API keys."""
    yield from _client_or_skip(settings, settings.keys_base_url, "LT_KEYS_BASE_URL")


@pytest.fixture(scope="session")
def flood_client(settings: Settings):
    """Client for LT_FLOOD_BASE_URL: a throwaway instance for -m flood."""
    yield from _client_or_skip(settings, settings.flood_base_url, "LT_FLOOD_BASE_URL")


# --- What to expect, and what the server says about itself -------------------------------

@pytest.fixture(scope="session")
def spec(settings: Settings):
    """The target's published behaviour (targets/<name>.toml). Tests expect this."""
    return settings.spec


@pytest.fixture(scope="session")
def capabilities(open_client: LTClient):
    """What the open instance reports about itself. Used for cross-checks, not as the spec."""
    return discover(open_client)


@pytest.fixture(scope="session")
def keys_capabilities(keys_client: LTClient):
    """What the API-key instance reports about itself."""
    return discover(keys_client)


# --- API keys from the handoff (missing key = skip, not fail) ----------------------------

def _key_or_skip(value: str | None, variable_name: str) -> str:
    if not value:
        pytest.skip(f"{variable_name} not set")
    return value


@pytest.fixture(scope="session")
def key_standard(settings: Settings) -> str:
    return _key_or_skip(settings.key_standard, "LT_KEY_STANDARD")


@pytest.fixture(scope="session")
def key_low_rpm(settings: Settings) -> str:
    return _key_or_skip(settings.key_low_rpm, "LT_KEY_LOW_RPM")


@pytest.fixture(scope="session")
def key_char50(settings: Settings) -> str:
    return _key_or_skip(settings.key_char50, "LT_KEY_CHAR50")
