"""Small helpers shared by the env/ scripts. Standard library only."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ENV_DIR = Path(__file__).resolve().parent
COMPOSE_FILE = ENV_DIR / "docker-compose.blackbox.yml"
# Everything the tester gets (and nothing else): CA certificate + API keys.
HANDOFF_DIR = ENV_DIR / "handoff"
CA_PATH = HANDOFF_DIR / "root.crt"
HANDOFF_ENV = HANDOFF_DIR / "handoff.env"
KEYS_DB = "/app/db/api_keys.db"

PROFILES = {
    "lt-open": "https://localhost:8443",
    "lt-keys": "https://localhost:8444",
    "lt-flood": "https://localhost:8445",
}


def compose(*args: str, check: bool = True, capture: bool = True) -> subprocess.CompletedProcess:
    cmd = ["docker", "compose", "-f", str(COMPOSE_FILE), *args]
    return subprocess.run(cmd, check=check, capture_output=capture, text=True)


def ltmanage(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return compose("exec", "-T", "lt-keys", "ltmanage", "keys", "--api-keys-db-path", KEYS_DB, *args, check=check)


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)
