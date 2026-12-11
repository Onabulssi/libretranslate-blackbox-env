"""Suite configuration, validated once, up front.

Three inputs, and nothing else about the server:

1. A **target file** (`targets/<name>.toml`, chosen by LT_TARGET, default `local`):
   URLs and the *published* behaviour of the deployment (limits, key rules). This is the
   spec the tests check against. It is written from the service's documentation, never
   from its code or configuration.
2. An **env file** (LT_ENV_FILE, default `.env.local`), typically the operator's
   handoff: CA bundle and API keys. Relative paths in it are relative to the file.
3. **Environment variables**, which override both (e.g. LT_BASE_URL, LT_TLS_VERIFY).
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

from dotenv import dotenv_values

SUITE_ROOT = Path(__file__).resolve().parent.parent
TARGETS_DIR = SUITE_ROOT / "targets"
DEFAULT_ENV_FILE = SUITE_ROOT / ".env.local"
UNKNOWN = -1


class ConfigError(ValueError):
    """Raised for a missing or invalid setting; the message names it."""


@dataclass(frozen=True)
class KeySpec:
    requests_per_minute: int = UNKNOWN
    char_limit: int = UNKNOWN


@dataclass(frozen=True)
class Spec:
    """Published behaviour of the target. UNKNOWN (-1) = not published: tests skip."""
    char_limit: int = UNKNOWN
    batch_limit: int = UNKNOWN
    alternatives_limit: int = UNKNOWN
    key_required: bool | None = None
    allowed_origin: str | None = None
    keyless_requests_per_minute: int = UNKNOWN
    flood_requests_per_minute: int = UNKNOWN
    flood_ban_after_violations: int = UNKNOWN
    api_keys: Mapping[str, KeySpec] = field(default_factory=dict)


@dataclass(frozen=True)
class Settings:
    target: str
    base_url: str
    keys_base_url: str | None = None
    flood_base_url: str | None = None
    ca_bundle: Path | None = None
    tls_verify: bool = True
    timeout: float = 30.0
    source_lang: str = "en"
    target_lang: str = "fr"
    allow_destructive: bool = False
    key_standard: str | None = field(default=None, repr=False)
    key_low_rpm: str | None = field(default=None, repr=False)
    key_char50: str | None = field(default=None, repr=False)
    spec: Spec = field(default_factory=Spec)

    @property
    def verify(self) -> bool | str:
        """Value for requests' `verify=`."""
        if not self.tls_verify:
            return False
        return str(self.ca_bundle) if self.ca_bundle else True

    @property
    def secrets(self) -> list[str]:
        return [k for k in (self.key_standard, self.key_low_rpm, self.key_char50) if k]


# --- target files ----------------------------------------------------------------------

def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_target(name_or_path: str, _seen: tuple[str, ...] = ()) -> dict[str, Any]:
    """Read targets/<name>.toml (or a path), following `extends = "<name>"`."""
    path = Path(name_or_path)
    if path.suffix != ".toml":
        path = TARGETS_DIR / f"{name_or_path}.toml"
    if not path.is_file():
        raise ConfigError(f"LT_TARGET: no target file {path}")
    key = str(path.resolve())
    if key in _seen:
        raise ConfigError(f"LT_TARGET: circular 'extends' in {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"LT_TARGET: {path} is not valid TOML: {e}") from None
    parent = data.pop("extends", None)
    if parent:
        data = _merge(load_target(parent, _seen + (key,)), data)
    data.setdefault("name", path.stem)
    return data


# --- value parsing -------------------------------------------------------------------

def _https_url(raw: Any, name: str, required: bool = False) -> str | None:
    raw = str(raw or "").strip()
    if not raw:
        if required:
            raise ConfigError(f"{name} is required (set urls.open in the target file, or LT_BASE_URL)")
        return None
    parts = urlsplit(raw)
    if parts.scheme != "https":
        raise ConfigError(f"{name} must be https:// (got {parts.scheme or 'no'} scheme in {raw!r})")
    if not parts.netloc:
        raise ConfigError(f"{name} has no host: {raw!r}")
    return raw.rstrip("/")


def _int(raw: Any, name: str, default: int = UNKNOWN) -> int:
    if raw is None or str(raw).strip() == "":
        return default
    if isinstance(raw, bool):
        raise ConfigError(f"{name} must be an integer (got {raw!r})")
    try:
        return int(str(raw).strip())
    except ValueError:
        raise ConfigError(f"{name} must be an integer (got {raw!r})") from None


def _bool(raw: Any, name: str, default: bool | None) -> bool | None:
    if isinstance(raw, bool):
        return raw
    s = str(raw or "").strip().lower()
    if not s:
        return default
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be true or false (got {raw!r})")


def _read_env_file(path: Path) -> dict[str, str]:
    """dotenv values, with a relative LT_CA_BUNDLE resolved against the file's folder."""
    values = {k: v for k, v in dotenv_values(path).items() if v is not None}
    ca = values.get("LT_CA_BUNDLE", "").strip()
    if ca and not Path(ca).is_absolute():
        values["LT_CA_BUNDLE"] = str((path.parent / ca).resolve())
    return values


def _spec(t: Mapping[str, Any]) -> Spec:
    limits, ki, fi = t.get("limits", {}), t.get("keys_instance", {}), t.get("flood_instance", {})
    keys = {
        role: KeySpec(
            requests_per_minute=_int(v.get("requests_per_minute"), f"api_keys.{role}.requests_per_minute"),
            char_limit=_int(v.get("char_limit"), f"api_keys.{role}.char_limit"),
        )
        for role, v in t.get("api_keys", {}).items()
    }
    return Spec(
        char_limit=_int(limits.get("char_limit"), "limits.char_limit"),
        batch_limit=_int(limits.get("batch_limit"), "limits.batch_limit"),
        alternatives_limit=_int(limits.get("alternatives_limit"), "limits.alternatives_limit"),
        key_required=_bool(ki.get("key_required"), "keys_instance.key_required", None),
        allowed_origin=ki.get("allowed_origin"),
        keyless_requests_per_minute=_int(ki.get("keyless_requests_per_minute"),
                                         "keys_instance.keyless_requests_per_minute"),
        flood_requests_per_minute=_int(fi.get("requests_per_minute"), "flood_instance.requests_per_minute"),
        flood_ban_after_violations=_int(fi.get("ban_after_violations"), "flood_instance.ban_after_violations"),
        api_keys=keys,
    )


def load_settings(env: Mapping[str, str] | None = None, env_file: Path | None = DEFAULT_ENV_FILE) -> Settings:
    """Build Settings from the target file, then `env_file`, then `env` (default os.environ).

    LT_ENV_FILE in the environment replaces `env_file`. Empty variables count as unset.
    """
    environ = {k: v for k, v in (os.environ if env is None else env).items() if v != ""}
    if environ.get("LT_ENV_FILE"):
        env_file = Path(environ["LT_ENV_FILE"])
        if not env_file.is_file():
            raise ConfigError(f"LT_ENV_FILE points to a missing file: {env_file}")
    values: dict[str, str] = {}
    if env_file is not None and env_file.is_file():
        values.update(_read_env_file(env_file))
    values.update(environ)

    target = load_target(values.get("LT_TARGET", "local"))
    urls, langs = target.get("urls", {}), target.get("languages", {})

    tls_verify = _bool(values.get("LT_TLS_VERIFY"), "LT_TLS_VERIFY", True)
    ca_bundle = None
    if values.get("LT_CA_BUNDLE"):
        ca_bundle = Path(values["LT_CA_BUNDLE"])
        if not ca_bundle.is_absolute():
            ca_bundle = (Path.cwd() / ca_bundle).resolve()
        if tls_verify and not ca_bundle.is_file():
            raise ConfigError(f"LT_CA_BUNDLE points to a missing file: {ca_bundle}")

    timeout = _int(values.get("LT_TIMEOUT"), "LT_TIMEOUT", 30)
    if timeout <= 0:
        raise ConfigError("LT_TIMEOUT must be > 0")

    return Settings(
        target=target["name"],
        base_url=_https_url(values.get("LT_BASE_URL", urls.get("open")), "LT_BASE_URL", required=True),
        keys_base_url=_https_url(values.get("LT_KEYS_BASE_URL", urls.get("keys")), "LT_KEYS_BASE_URL"),
        flood_base_url=_https_url(values.get("LT_FLOOD_BASE_URL", urls.get("flood")), "LT_FLOOD_BASE_URL"),
        ca_bundle=ca_bundle,
        tls_verify=tls_verify,
        timeout=float(timeout),
        source_lang=values.get("LT_SOURCE_LANG", langs.get("source", "en")),
        target_lang=values.get("LT_TARGET_LANG", langs.get("target", "fr")),
        allow_destructive=_bool(values.get("LT_ALLOW_DESTRUCTIVE"), "LT_ALLOW_DESTRUCTIVE", False),
        key_standard=values.get("LT_KEY_STANDARD"),
        key_low_rpm=values.get("LT_KEY_LOW_RPM"),
        key_char50=values.get("LT_KEY_CHAR50"),
        spec=_spec(target),
    )
