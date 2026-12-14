"""Create the test API keys in lt-keys and write handoff/handoff.env for the tester.

The handoff holds only what a tester of a hosted service would be given: the CA
certificate (written by wait_healthy.py) and API keys. URLs and limits are published in
README.md; the tester records them in their own target file.

Idempotent: keys listed in an existing handoff.env are removed first, so repeated runs
never leave stale keys behind. Key values are written only to handoff.env (git-ignored)
and never printed.

Usage:
    python environment/seed_keys.py
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from _compose import CA_PATH, HANDOFF_ENV, fail, ltmanage

# name -> (requests per minute, char limit or 0 for "use the server's")
KEYS = {
    "LT_KEY_STANDARD": (120, 0),
    "LT_KEY_LOW_RPM": (5, 0),
    "LT_KEY_CHAR50": (120, 50),
}


def read_handoff() -> dict[str, str]:
    if not HANDOFF_ENV.is_file():
        return {}
    out = {}
    for line in HANDOFF_ENV.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def count_keys() -> int:
    out = ltmanage().stdout.strip().splitlines()
    return 0 if out == ["There are no API keys"] else len([l for l in out if ":" in l])


def main() -> None:
    if not CA_PATH.is_file():
        fail("CA bundle missing; run environment/wait_healthy.py first")

    old = read_handoff()
    removed = 0
    for name in KEYS:
        if old.get(name):
            ltmanage("remove", old[name], check=False)
            removed += 1

    new = {}
    for name, (rpm, chars) in KEYS.items():
        key = str(uuid.uuid4())
        args = ["add", str(rpm), "--key", key]
        if chars:
            args += ["--char-limit", str(chars)]
        res = ltmanage(*args, check=False)
        if res.returncode != 0:
            fail(f"ltmanage add failed for {name}: {res.stdout.strip()} {res.stderr.strip()}")
        new[name] = key

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    lines = [
        f"# Handoff from libretranslate-blackbox-env, generated {stamp}.",
        "# Contains API keys: do not commit. Relative paths are relative to this file.",
        f"LT_CA_BUNDLE={CA_PATH.name}",
        *(f"{name}={key}" for name, key in new.items()),
    ]
    HANDOFF_ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")

    total = count_keys()
    print(f"removed {removed} old key(s), added {len(new)}; lt-keys now holds {total} key(s)")
    print(f"wrote {HANDOFF_ENV}")
    if total != len(KEYS):
        print(f"WARNING: expected exactly {len(KEYS)} keys in the database, found {total}")


if __name__ == "__main__":
    main()
