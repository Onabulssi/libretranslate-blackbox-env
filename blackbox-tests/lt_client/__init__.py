"""Black-box HTTPS client and assertions for LibreTranslate. Never imports libretranslate."""
from .assertions import assert_schema, assert_status, check_response, describe
from .capabilities import Capabilities, discover
from .client import LTClient
from .config import ConfigError, KeySpec, Settings, Spec, load_settings

__all__ = [
    "LTClient", "Settings", "Spec", "KeySpec", "ConfigError", "load_settings", "Capabilities", "discover",
    "assert_status", "assert_schema", "check_response", "describe",
]
