# LibreTranslate test environment (operator side)

This folder runs the **system under test** for the black-box suite, which lives in a
separate repository (`libretranslate-blackbox-tests`). The suite never reads this folder,
the containers or the source. It gets only what a client of a hosted service would get:

1. the published service description below (URLs and limits), and
2. a **handoff** folder: the CA certificate and the API keys.

Everything that needs inside access (Docker, `ltmanage`, the key database) happens here.

## Start, provision, stop

```powershell
docker compose -f docker-compose.blackbox.yml up -d
```
```powershell
python wait_healthy.py     # copies the CA to handoff/root.crt, waits for /health over HTTPS
```
```powershell
python seed_keys.py        # (re)creates the test keys, writes handoff/handoff.env
```
```powershell
docker compose -f docker-compose.blackbox.yml --profile flood up -d lt-flood   # only for flood tests
```
```powershell
docker compose -f docker-compose.blackbox.yml down        # add -v to also drop keys and the CA
```

Give the tester the `handoff/` folder. It contains API keys: don't commit or share it in chat.

## Published service description

This is the contract the tester writes their target file from. Keep it in step with
`docker-compose.blackbox.yml`: if the two disagree, the black-box suite is supposed to notice.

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
  `LT_IMAGE`), started with `./venv/bin/libretranslate --host 0.0.0.0`. The image's own
  `scripts/entrypoint.sh` has CRLF line endings (it was built from a Windows checkout)
  and can't run.
- `redis`: shared rate-limit and IP-ban counters (`memory://` would be per process).
- `caddy`: TLS termination with its own local CA. It's the only service on the external
  `lt-edge` network and the only one publishing ports (on 127.0.0.1). LibreTranslate and
  Redis are on an internal network with no published ports.
- The original `lt-en-fr` container is stopped, not removed (`docker start lt-en-fr`).
