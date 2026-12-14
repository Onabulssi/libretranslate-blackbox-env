"""Export Caddy's local root CA to handoff/, then wait until every instance answers /health over HTTPS.

Usage:
    python environment/wait_healthy.py            # lt-open + lt-keys
    python environment/wait_healthy.py --flood    # also lt-flood (start it with `--profile flood up -d`)

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import ssl
import time
import urllib.error
import urllib.request

from _compose import CA_PATH, PROFILES, compose, fail


def export_ca(timeout: float) -> None:
    CA_PATH.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        res = compose("cp", "caddy:/data/caddy/pki/authorities/local/root.crt", str(CA_PATH), check=False)
        if res.returncode == 0 and CA_PATH.is_file() and CA_PATH.stat().st_size > 0:
            print(f"CA exported to {CA_PATH}")
            return
        if time.monotonic() > deadline:
            fail(f"could not copy Caddy's root CA: {res.stderr.strip()}")
        time.sleep(2)


def healthy(url: str, ctx: ssl.SSLContext) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(url + "/health", context=ctx, timeout=10) as r:
            body = json.loads(r.read().decode("utf-8"))
            return r.status == 200 and body.get("status") == "ok", f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:  # connection refused, TLS not ready yet, ...
        return False, type(e).__name__


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--flood", action="store_true", help="also wait for lt-flood")
    p.add_argument("--timeout", type=float, default=900, help="seconds (default 900)")
    a = p.parse_args()

    export_ca(timeout=60)
    ctx = ssl.create_default_context(cafile=str(CA_PATH))

    targets = {k: v for k, v in PROFILES.items() if a.flood or k != "lt-flood"}
    start = time.monotonic()
    pending = dict(targets)
    last_note = 0.0
    while pending:
        for name, url in list(pending.items()):
            ok, note = healthy(url, ctx)
            if ok:
                print(f"{name:9} {url} healthy after {time.monotonic() - start:.0f}s")
                del pending[name]
        if not pending:
            break
        elapsed = time.monotonic() - start
        if elapsed > a.timeout:
            print(compose("logs", "--tail", "100", check=False).stdout)
            fail(f"not healthy after {a.timeout:.0f}s: {', '.join(pending)}")
        if elapsed - last_note >= 30:
            print(f"waiting ({elapsed:.0f}s): {', '.join(f'{n}={healthy(u, ctx)[1]}' for n, u in pending.items())}")
            last_note = elapsed
        time.sleep(5)


if __name__ == "__main__":
    main()
