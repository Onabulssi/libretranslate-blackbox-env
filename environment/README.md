# LibreTranslate test environment (operator side)

This folder runs the **system under test**: LibreTranslate behind an HTTPS proxy.

The black-box suite in [`../blackbox-tests/`](../blackbox-tests/) never reads this folder,
the containers or the LibreTranslate source. It gets only what a client of a hosted
service would get:

1. the published service description below (URLs and limits), and
2. a **handoff** folder: the CA certificate and the API keys.

Everything that needs inside access (Docker, `ltmanage`, the key database) happens here.

| File | What |
|---|---|
| `docker-compose.yml` | The services: three LibreTranslate instances, Redis and Caddy |
| `docker-compose.gunicorn.yml` | Optional override: gunicorn with 4 workers per instance (production mode, what CI runs) |
| `Caddyfile` | TLS termination and routing for the three instances |
| `wait_healthy.py` | Copies the CA to `handoff/root.crt`, waits for `/health` over HTTPS |
| `seed_keys.py` | (Re)creates the test API keys, writes `handoff/handoff.env` |
| `_compose.py` | Helpers shared by the two scripts |
| `image/en-fr.Dockerfile` | LibreTranslate `v1.11.0` (pinned by digest) with the en/fr models installed at build time |
| `handoff/` | Generated: CA certificate and API keys for the tester. Git-ignored |

## Start, provision, stop

The services can't download models (their network has no route out), so build the
`libretranslate:en-fr` image first, once, and again whenever the base image changes. From
the repository root:

```powershell
docker build -f environment/image/en-fr.Dockerfile -t libretranslate:en-fr environment/image
```

Then run these from this folder (`environment/`). To run gunicorn as CI does, add
`-f docker-compose.yml -f docker-compose.gunicorn.yml` to every `docker compose` command
(see [How it's built](#how-its-built)).

```powershell
docker compose up -d
```
```powershell
python wait_healthy.py     # copies the CA to handoff/root.crt, waits for /health over HTTPS
```
```powershell
python seed_keys.py        # (re)creates the test keys, writes handoff/handoff.env
```
```powershell
docker compose --profile flood up -d lt-flood   # only for flood tests
```
```powershell
docker compose down        # add -v to also drop keys and the CA
```

Give the tester the `handoff/` folder. It contains API keys: don't commit or share it in chat.

## Run the black-box tests

From `../blackbox-tests/`, in a container that can reach only the HTTPS proxy:

```powershell
.\runner\run.ps1 -Handoff ..\environment\handoff
```

See [`blackbox-tests/README.md`](../blackbox-tests/README.md) for host runs and other targets.
CI: [`.github/workflows/blackbox.yml`](../.github/workflows/blackbox.yml) does the same on
every push to `main` and on pull requests. It builds `libretranslate:en-fr` from the
published `libretranslate/libretranslate` image, pinned to release `v1.11.0` by digest
(`sha256:0fc2e45e252c…`), with the en/fr models installed
([`image/en-fr.Dockerfile`](image/en-fr.Dockerfile): the internal network can't download them),
starts this environment in gunicorn mode, checks that each instance runs 4 gunicorn workers,
seeds keys for that run only, runs the suite and uploads the JUnit report. Run it by hand to
pick another base image or add pytest arguments. Two more workflows set up the environment
the same way:
[`nightly-ratelimit.yml`](../.github/workflows/nightly-ratelimit.yml) runs the opt-in
`-m ratelimit` tests every night, and
[`random-order.yml`](../.github/workflows/random-order.yml), started by hand, runs the suite
several times in random order (clearing the Redis counters between runs).

To move to another LibreTranslate release, change the base image in
`image/en-fr.Dockerfile` and in `blackbox.yml` (job default and `base_image` input) and
`random-order.yml` (`base_image` input), in one pull request.

## Published service description

This is the contract the tester writes their target file from. Keep it in step with
`docker-compose.yml`: if the two disagree, the black-box suite is supposed to notice.

| Instance | From this machine | From the `lt-edge` Docker network |
|---|---|---|
| Open | `https://localhost:8443` | `https://open.lt.test:8443` |
| Keys | `https://localhost:8444` | `https://keys.lt.test:8444` |
| Flood (on request) | `https://localhost:8445` | `https://flood.lt.test:8445` |

TLS: certificates are issued by a private CA (`handoff/root.crt`). TLS 1.2 and 1.3 only.

| Setting | Open | Keys | Flood |
|---|---|---|---|
| Languages | en ↔ fr | en ↔ fr | en ↔ fr |
| Max characters per text | 500 | 500 | 500 |
| Max texts per batch | 5 | 5 | 5 |
| Max alternatives | 3 | 3 | 3 |
| API key required | no | yes, unless `Origin: https://allowed.example` | no |
| Requests per minute without a key (per client IP) | unlimited | 10 | 2 |
| IP ban | no | no | after 2 rate-limit violations |

API keys in the handoff:

| Variable | Requests per minute | Max characters per text |
|---|---|---|
| `LT_KEY_STANDARD` | 120 | server default (500) |
| `LT_KEY_LOW_RPM` | 5 | server default (500) |
| `LT_KEY_CHAR50` | 120 | 50 |

## How it's built

- `lt-open`, `lt-keys`, `lt-flood`: the local `libretranslate:en-fr` image (override with
  `LT_IMAGE`). By default each runs as one process, started with
  `./venv/bin/libretranslate --host 0.0.0.0`: the image's own `scripts/entrypoint.sh` has
  CRLF line endings (it was built from a Windows checkout) and can't run as is.
- **Production mode (CI uses it):** add `-f docker-compose.gunicorn.yml` to every
  `docker compose` command to serve each instance with gunicorn and 4 workers, through the
  image's own entrypoint (carriage returns stripped). It also sets `FORWARDED_ALLOW_IPS`:
  under gunicorn, download links get their `https://` scheme from the proxy's
  `X-Forwarded-Proto`, which gunicorn otherwise ignores.

  ```powershell
  docker compose -f docker-compose.yml -f docker-compose.gunicorn.yml up -d
  ```
- `redis`: shared rate-limit and IP-ban counters (`memory://` would be per process).
- `caddy`: TLS termination with its own local CA. It's the only service on the external
  `lt-edge` network and the only one publishing ports (on 127.0.0.1). LibreTranslate and
  Redis are on an internal network with no published ports.
- The original `lt-en-fr` container is stopped, not removed (`docker start lt-en-fr`).
