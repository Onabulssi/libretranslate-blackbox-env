"""Shared fixtures. Configuration is validated before collection: a bad setting stops
the run with one clear message instead of failing every test."""
from __future__ import annotations

import warnings

import pytest

from lt_client import ConfigError, LTClient, Settings, discover, load_settings
from lt_client.redact import register_secret

_SETTINGS_KEY = pytest.StashKey[Settings]()


def pytest_configure(config: pytest.Config) -> None:
    try:
        settings = load_settings()
    except ConfigError as e:
        raise pytest.UsageError(f"configuration: {e}") from None
    register_secret(*settings.secrets)
    if not settings.tls_verify:
        warnings.warn("LT_TLS_VERIFY=false: TLS certificates are NOT being checked", stacklevel=1)
    config.stash[_SETTINGS_KEY] = settings


def pytest_report_header(config: pytest.Config) -> list[str]:
    s = config.stash[_SETTINGS_KEY]
    tls = "OFF" if not s.tls_verify else (f"CA bundle {s.ca_bundle}" if s.ca_bundle else "system trust store")
    keys = ", ".join(n for n, v in (("standard", s.key_standard), ("low_rpm", s.key_low_rpm),
                                    ("char50", s.key_char50)) if v) or "none"
    return [
        f"target: {s.target}   LT_BASE_URL: {s.base_url}",
        f"LT_KEYS_BASE_URL: {s.keys_base_url or '-'}   LT_FLOOD_BASE_URL: {s.flood_base_url or '-'}",
        f"TLS verify: {tls}   pair: {s.source_lang}->{s.target_lang}   keys: {keys}",
    ]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    s = config.stash[_SETTINGS_KEY]
    if s.allow_destructive:
        return
    skip = pytest.mark.skip(reason="flood tests ban the runner IP; set LT_ALLOW_DESTRUCTIVE=true")
    for item in items:
        if "flood" in item.keywords:
            item.add_marker(skip)


# --- settings & clients --------------------------------------------------------------

@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    return pytestconfig.stash[_SETTINGS_KEY]


def _client(settings: Settings, url: str | None, name: str):
    if not url:
        pytest.skip(f"{name} not set")
    c = LTClient(url, verify=settings.verify, timeout=settings.timeout)
    yield c
    c.close()


@pytest.fixture(scope="session")
def open_client(settings: Settings):
    """Client for LT_BASE_URL (the main instance under test)."""
    yield from _client(settings, settings.base_url, "LT_BASE_URL")


@pytest.fixture(scope="session")
def keys_client(settings: Settings):
    """Client for LT_KEYS_BASE_URL (instance with --api-keys)."""
    yield from _client(settings, settings.keys_base_url, "LT_KEYS_BASE_URL")


@pytest.fixture(scope="session")
def flood_client(settings: Settings):
    """Client for LT_FLOOD_BASE_URL (throwaway instance for -m flood)."""
    yield from _client(settings, settings.flood_base_url, "LT_FLOOD_BASE_URL")


@pytest.fixture(scope="session")
def spec(settings: Settings):
    """Published behaviour of the target (from targets/<name>.toml): what tests expect."""
    return settings.spec


@pytest.fixture(scope="session")
def capabilities(open_client: LTClient):
    """What the open instance reports about itself (not the spec)."""
    return discover(open_client)


@pytest.fixture(scope="session")
def keys_capabilities(keys_client: LTClient):
    return discover(keys_client)


# --- API keys (skip, don't fail, when not provided) ------------------------------------

def _key(value: str | None, name: str) -> str:
    if not value:
        pytest.skip(f"{name} not set")
    return value


@pytest.fixture(scope="session")
def key_standard(settings: Settings) -> str:
    return _key(settings.key_standard, "LT_KEY_STANDARD")


@pytest.fixture(scope="session")
def key_low_rpm(settings: Settings) -> str:
    return _key(settings.key_low_rpm, "LT_KEY_LOW_RPM")


@pytest.fixture(scope="session")
def key_char50(settings: Settings) -> str:
    return _key(settings.key_char50, "LT_KEY_CHAR50")
