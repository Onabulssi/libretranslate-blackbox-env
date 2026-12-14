# Black-box HTTPS API test suite: plan

**Status (2026-12-15):**
- **Phase 0** built and passing: 23 transport tests (`tests/test_00_transport.py`).
- **Findings F1–F18** automated (`tests/test_05_findings.py`, see [Findings as tests](#findings-as-tests-teststest_05_findingspy)). Default run on the pinned `v1.11.0` image under gunicorn: 32 passed, 16 xfailed (known defects), 3 deselected (`ratelimit`).
- **Phase 5, CI part** built: three GitHub Actions workflows (see [Phase 5](#phase-5-reporting-ci--hand-off)). `findings.md`, the flood job and the hosted job are still plans.
- **Phases 1–4** are still plans. Each phase can be built, reviewed and run on its own.
**Goal:** A separate test suite that checks a **running** LibreTranslate service **over HTTPS**, using only its public HTTP API and its published description. It covers the gaps that matter to enterprise users: rate limits, API-key enforcement and payload boundary validation. The tests check **status codes, headers and JSON response schemas**. They never check exact translated text.

---

## 1. Principles

| Principle | What it means in practice |
|---|---|
| **Self-contained** | The suite lives in its own folder, `blackbox-tests/`, of the `libretranslate-blackbox-env` repository, next to the environment but not part of it. It has its own dependencies and container image. It never imports `libretranslate.*`, nothing in `lt_client/` or `tests/` calls Docker, and it reads nothing outside its folder except the handoff it is given. It could be moved to another repository unchanged. |
| **Black-box inputs only** | The suite gets exactly what a client of a hosted service gets: (1) a **target file** with the URLs and the *published* limits, (2) a **handoff** from the operator with the CA certificate and API keys. Nothing else about the server. |
| **Spec, not source** | Expected results come from published sources only (§4). Notes from reading the source live in `docs/code-review-notes.md`. They help choose inputs, but they are never the reason a test expects a value. |
| **Network-only access** | The reference run is from a runner container on the `lt-edge` Docker network, where only the HTTPS proxy can be reached. LibreTranslate and Redis can't even be resolved by name from there. |
| **HTTPS only** | Every URL must be `https://`. Certificates are checked by default (a CA bundle for a private CA). `LT_TLS_VERIFY=false` is an explicit escape hatch that prints a warning. |
| **Schema, not text** | Responses are validated with JSON Schema (Draft 2020-12). For translations the suite asserts *type and shape*, never *content*, because model output changes between model versions. |
| **Skip what isn't published** | A test that needs a limit the target file doesn't publish is **skipped with a reason**, not failed and not guessed. |
| **Non-destructive by default** | Rate-limit and flood tests deliberately trip limits, so they are opt-in (`-m ratelimit`, `-m flood`). Run them only against an instance whose operator agreed. |

---

## 2. Who runs what

There are two sides, kept in two places. The suite only ever sees the right-hand column.

| | Operator side (system under test) | Tester side (`blackbox-tests/`) |
|---|---|---|
| Where | `environment/` in the `libretranslate-blackbox-env` repository | `blackbox-tests/` in the same repository |
| Knows | Docker, `ltmanage`, the key database, the server config | The published service description, a CA certificate, API keys |
| Produces | A running service + `handoff/` (`root.crt`, `handoff.env` with the keys) + a published service description (its `README.md`) | Test results, `reports/` |
| For a hosted environment | The hosting team | Same suite, a different target file and handoff |

### 2a. Operator side: local test environment

Documented in `environment/README.md`. In short:
- **Docker Compose project `lt-blackbox`**: three LibreTranslate instances from the local `libretranslate:en-fr` image (`lt-open` without keys, `lt-keys` with keys required, `lt-flood` on request). Plus Redis for shared rate-limit counters, and Caddy for TLS with its own local CA. Each instance runs as one process by default; with `docker-compose.gunicorn.yml` (what CI runs) each runs gunicorn with 4 workers.
- **Network isolation.** LibreTranslate and Redis are on an internal network with no published ports. Caddy is the only service on the external `lt-edge` network, and the only one publishing ports (on 127.0.0.1). It answers on `localhost:8443/8444/8445` from this machine and on `open/keys/flood.lt.test` from `lt-edge`.
- **Provisioning.** `wait_healthy.py` copies the CA to `handoff/root.crt`; `seed_keys.py` creates the three test keys and writes `handoff/handoff.env`. Both scripts are the operator's, not the suite's.
- **Published service description.** URLs, TLS, languages, limits and key quotas, as a table in the README. This is what the tester's target file is written from.

### 2b. Tester side: `blackbox-tests/`

- `targets/<name>.toml`: one file per deployment. It records the published description (URLs, limits, key quotas). `local.toml` is for this machine, `local-docker.toml` for the runner container (same limits, different URLs), and `example-hosted.toml` is a template.
- The handoff is read through `LT_ENV_FILE`. Relative paths in it (the CA) resolve against the file's own folder, so the same handoff works on the host and mounted at `/handoff` in the container.
- `runner/`: a container image with the suite only, plus `run.ps1` / `run.sh` that run it on a given Docker network with the handoff mounted read-only.

### 2c. Hosted environment (staging, QA)

Write `targets/<name>.toml` from that environment's documentation. Get the keys (and a CA bundle if it uses a private CA) from its operator as a handoff folder, then run with `LT_TARGET=<name>`. Run on the host, or with `runner/run.ps1 -Network bridge -Target <name>`. The operator's written agreement is needed before `-m ratelimit` / `-m flood`. Do **not** point the suite at the public `libretranslate.com` instance.

---

## 3. Environment & prerequisites

### Runner machine

| Requirement | Version | Checked on this machine |
|---|---|---|
| OS | Windows 11, macOS or Linux | Windows 11 Enterprise |
| Python (for host runs) | ≥ 3.11 (`tomllib`) | 3.12.10 ✓ |
| Docker Desktop / Engine + Compose v2 (for the runner container, and on the operator side) | ≥ 24 | Docker 29.9.3 ✓ |
| Network | HTTPS to the target. For the local environment: `127.0.0.1:8443–8445`, or the `lt-edge` Docker network | ✓ |

### Test dependencies (`requirements.txt`)

`pytest`, `requests`, `jsonschema`, `python-dotenv`, `pytest-timeout`, `pytest-rerunfailures` (startup flakiness only), `pytest-html`, `pytest-random-order` (off unless its options are given; used by the random-order CI workflow). Pinned.

### Configuration (target file + env file + environment variables)

Settings are loaded in that order; later sources win. Empty variables count as unset.

| Setting | Where | Meaning |
|---|---|---|
| `LT_TARGET` | env | Name in `targets/` or a path to a `.toml`. Default `local` |
| `urls.open` / `urls.keys` / `urls.flood` | target | Instance URLs. Must be `https://`. `open` is required. Override with `LT_BASE_URL` / `LT_KEYS_BASE_URL` / `LT_FLOOD_BASE_URL` |
| `languages.source` / `languages.target` | target | Pair under test (override: `LT_SOURCE_LANG` / `LT_TARGET_LANG`) |
| `limits.char_limit` / `batch_limit` / `alternatives_limit` | target | Published limits. Leave one out and the tests that need it skip |
| `keys_instance.*` | target | `key_required`, `allowed_origin`, `keyless_requests_per_minute` |
| `flood_instance.*` | target | `requests_per_minute`, `ban_after_violations` |
| `api_keys.<role>.*` | target | Published quotas of the handed-over keys: `requests_per_minute`, `char_limit` |
| `LT_ENV_FILE` | env | The handoff file (default `.env.local` in this repo) |
| `LT_CA_BUNDLE` | handoff / env | CA certificate for a private CA |
| `LT_KEY_STANDARD`, `LT_KEY_LOW_RPM`, `LT_KEY_CHAR50` | handoff / env | Keys for the roles in `api_keys` |
| `LT_TLS_VERIFY` | env | Default `true` |
| `LT_TIMEOUT` | env | Per-request timeout in seconds, default 30 |
| `LT_ALLOW_DESTRUCTIVE` | env | Must be `true` before `-m flood` runs |

### Steps to run (verified on this machine)

Operator side. Build the image once (or after the base image changes), from the repository root:
```powershell
docker build -f environment/image/en-fr.Dockerfile -t libretranslate:en-fr environment/image
```

Then in `environment/` (add `-f docker-compose.yml -f docker-compose.gunicorn.yml` to run gunicorn as CI does):
```powershell
docker compose up -d
```
```powershell
python wait_healthy.py
```
```powershell
python seed_keys.py
```

Tester side, in `blackbox-tests`. The reference run is from a container on `lt-edge`, which can reach only the proxy:
```powershell
.\runner\run.ps1 -Handoff ..\environment\handoff
```
```powershell
.\runner\run.ps1 -Handoff ..\environment\handoff -- -m ratelimit
```

Or from this machine (quicker while writing tests):
```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
```
```powershell
$env:LT_ENV_FILE = "..\environment\handoff\handoff.env"; .\.venv\Scripts\python -m pytest
```

---

## 4. Where expected results come from

Every expected value in a test must come from one of these sources. The test-case tables mark each case with one:

| Tag | Source | Examples |
|---|---|---|
| **P** | **Published service description**: the target file, written from the operator's README or the hosted environment's docs | `char_limit = 500` → 500 chars OK, 501 rejected; `LT_KEY_LOW_RPM` = 5/min → 6th request throttled |
| **D** | **Public API documentation**: the OpenAPI description the service publishes at `GET /spec`, and the public LibreTranslate API docs | Documented response codes per endpoint (400 invalid request, 403 banned/invalid key, 429 slow down, 500 error) and documented fields |
| **G** | **General rules** for any HTTP API: RFC 9110 semantics and the suite's own invariants | No 5xx for any client input; errors are JSON; 404/405 for unknown paths and methods; TLS 1.2+; an unknown key is rejected |

A case whose expected value can only be justified by the source code is written as **observe**. It records what the server does and never fails. If a published source for it turns up later, it gets a tag and becomes an assertion.

`docs/code-review-notes.md` (H1–H15) lists what reading the source suggests might break. It's used to pick inputs (e.g. "send `alternatives` as a string"). The expected result for that input still comes from P, D or G (here G: a client error gets a 4xx, not a 500).

---

## 5. Suite layout

```
libretranslate-blackbox-env/            ← the repository
  environment/                ← operator side (see environment/README.md)
    docker-compose.yml  docker-compose.gunicorn.yml  Caddyfile  README.md
    wait_healthy.py  seed_keys.py  _compose.py
    image/en-fr.Dockerfile    ← LibreTranslate v1.11.0 (pinned by digest) + en/fr models
    handoff/                  ← root.crt + handoff.env (git-ignored)
  .github/workflows/          ← blackbox.yml, nightly-ratelimit.yml, random-order.yml (Phase 5)
  blackbox-tests/             ← tester side: this folder
    PLAN.md                   ← this file
    README.md                 ← how to run (short; links here)
    requirements.txt  pytest.ini  .env.example  .gitignore  .dockerignore
    docs/
      code-review-notes.md    ← H1–H15, from reading the source; not test input
    targets/                  ← published description per deployment (the spec)
      local.toml  local-docker.toml  example-hosted.toml
    schemas/                  ← JSON Schema files, one per response shape
      health.json  error.json   (Phase 1 adds the rest)
    lt_client/                ← config, HTTP client (no retries), assertions, redaction
      config.py  client.py  capabilities.py  assertions.py  redact.py   (report.py in Phase 5)
    runner/
      Dockerfile  run.ps1  run.sh
      summarize_runs.py       ← one report for repeated random-order runs (CI)
    execution-logs/           ← write-ups of notable runs
    reports/                  ← junit.xml, report.html, findings.md (git-ignored)
    tests/
      conftest.py             ← settings, spec, clients, reported capabilities, key fixtures
      test_00_transport.py    ← Phase 0
      test_05_findings.py     ← findings F1–F18 from the live validation (see "Findings as tests")
      (Phase 1–4 add test_10_contract.py … test_50_flood.py and cases/payload_cases.py)

```

Shared helpers:
- `spec` fixture: the target's published behaviour (`Settings.spec`). Tests read limits from here.
- `capabilities` / `keys_capabilities` fixtures: what the server *reports* (`/frontend/settings`, `/languages`). Used to cross-check the spec and to skip switched-off features, never as the expected value.
- `assert_status`, `assert_schema`, `check_response`: on failure they print the method, path, status and a body excerpt with keys redacted.
- A fresh-key fixture is **not** possible black-box. Rate-limit tests instead wait for the moving window to clear (≤ 60 s) before they start, so each test begins with a full quota.

---

## 6. Phases

Each phase ends with a short review: the tests run green (or as documented xfail) from the runner container, and PLAN.md is updated with anything learned.

**Rules that apply to every phase**
- **Universal invariants.** A shared `check_response()` runs on *every* response:
  - no 5xx for any client input;
  - every 4xx/5xx body matches `error.json`;
  - `Content-Type` is `application/json` on API routes;
  - the response time is under the per-request timeout (30 s).
  A test that only checks a status code gets these checks for free.
- **Case IDs.** Every test has a stable ID (`T0-01`, `C1-05`, …) in its name and in the report, so a defect can be referred to by ID.
- **Source tags.** Every expected value carries P, D, G or *observe* (§4). Phase 1 adds the tags to the case tables below as each case is built. Cases still unmarked are drafts.
- **Expected-defect handling.** When a test fails in a way that `docs/code-review-notes.md` predicted, it is marked `xfail(strict=True, reason="H<n>: …")`. If a prediction turns out wrong, the note is corrected. The expected value never changes to match the code.
- **Effort.** The estimates are for one engineer who knows Python/pytest. They include review and fixing the plan where reality differs.

| Phase | Focus | Depends on | Effort | Runs by default |
|---|---|---|---|---|
| 0 | Environment & harness | – | 2 d | yes |
| 1 | Contract baseline | 0 | 2 d | yes |
| 2 | Payload boundaries | 1 | 3–4 d | yes |
| 3 | API keys | 1 | 2 d | yes |
| 4 | Rate limits & flood | 3 | 2–3 d | no (`-m ratelimit`, `-m flood`) |
| 5 | Reporting & CI | 0–4 | 2 d | – |

Phases 2 and 3 only depend on Phase 1, so two people can build them at the same time.

---

### Phase 0: Environment & harness

**Objective.** A service anyone can bring up, a strict boundary between the operator and the tester, and a test skeleton that later phases only add test files to.

**Deliverables: operator side** (`environment/`)

| File | Contents |
|---|---|
| `docker-compose.yml` | `lt-open`, `lt-keys`, `redis`, `caddy`, plus `lt-flood` under `profiles: [flood]`. The LibreTranslate services share one YAML anchor (image, entrypoint override, healthcheck) and differ only in environment. Networks: `backend` (internal) and `lt-edge` (external, Caddy only, with `*.lt.test` aliases) |
| `docker-compose.gunicorn.yml` | *(added 2026-12-14)* Optional override: the image's own entrypoint, gunicorn with 4 workers per instance, `FORWARDED_ALLOW_IPS` so download links keep `https://`. CI always uses it |
| `image/en-fr.Dockerfile` | The published image (pinned to `v1.11.0` by digest since 2026-12-15) with the en/fr models installed at build time, because the internal network can't download them |
| `Caddyfile` | Local CA, no trust-store install, no HTTP redirects. Each instance answers on `localhost:<port>` and `<name>.lt.test:<port>`. No `trusted_proxies`, so client-sent `X-Forwarded-For` is replaced |
| `wait_healthy.py` | Copies the CA to `handoff/root.crt`, then waits for `/health` over HTTPS on each instance (default 900 s; `--flood` adds `lt-flood`). On timeout, prints the last 100 log lines |
| `seed_keys.py` | Removes the keys named in the previous handoff, adds 3 new UUID keys with `ltmanage`, writes `handoff/handoff.env`, checks the database holds exactly 3. Never prints key values |
| `README.md` | How to run it, and the **published service description** the target file is written from |

**Deliverables: tester side** (`blackbox-tests/`)

| File | Contents |
|---|---|
| `targets/local.toml`, `local-docker.toml`, `example-hosted.toml` | The spec per deployment (§3). `local-docker` uses `extends = "local"` and overrides only the URLs |
| `lt_client/config.py` | Loads target → env file → environment. Validates https URLs, integers, booleans, the CA file and TOML syntax, failing on the first problem with a clear message. Supports `extends`. Resolves relative CA paths against the env file. Keeps keys out of `repr()` |
| `lt_client/client.py` | `LTClient` with endpoint helpers and `raw()` for malformed bodies. No retries. `Accept-Language: en`. Logs each call with keys redacted |
| `lt_client/assertions.py`, `redact.py`, `capabilities.py` | Status/schema/invariant checks; key redaction; what the server reports about itself |
| `schemas/health.json`, `schemas/error.json` | The first two schemas |
| `tests/conftest.py` | Validates settings before collection (a bad setting is a usage error, exit code 4). Report header shows the target, URLs, TLS mode and which keys are set. Fixtures as in §5. `flood` tests are skipped unless `LT_ALLOW_DESTRUCTIVE=true` |
| `runner/Dockerfile` | `python:3.12-slim` + the suite, run as a non-root user. Defaults: `LT_TARGET=local-docker`, `LT_ENV_FILE=/handoff/handoff.env` |
| `runner/run.ps1`, `runner/run.sh` | Build the image, then run it on `-Network` (default `lt-edge`) with the handoff mounted read-only and `reports/` mounted. Arguments after `--` go to pytest |
| `pytest.ini`, `requirements.txt`, `.env.example`, `.gitignore`, `.dockerignore` | As in §3 |

**Test cases (`tests/test_00_transport.py`)**

| ID | Case | Expected | Source |
|---|---|---|---|
| T0-01 | A URL that isn't `https://` (env or target file), `https://` with no host, a target with no `urls.open`, invalid TOML | `ConfigError` with a clear message, raised before any request is sent | G (suite rule) |
| T0-02 | `GET /health` over HTTPS with the CA bundle, on each instance | 200, matches `health.json` | D |
| T0-03 | Same request with no CA bundle (system trust store) | `SSLError`, and the same request with checks off returns 200 (so the failure is about trust) | G |
| T0-04 | Plain `http://` to the HTTPS port | Not 200 | P (HTTPS only) |
| T0-05 | TLS 1.0 / 1.1 handshake; TLS 1.2-only handshake; default handshake | 1.0 / 1.1: server sends a `protocol_version` alert. 1.2-only: accepted. Default: TLS 1.2 or 1.3 | P (TLS 1.2 and 1.3) |
| T0-06 | `OPTIONS /translate` preflight; a real `POST /translate` with `Origin` | CORS allow headers present | G |
| T0-07 | `GET /health`, `/languages`, `/frontend/settings` on each instance | `Content-Type: application/json` | D |

**Exit criteria.**
- On a clean Windows machine, the §3 steps pass without manual edits, from the host and from the runner container.
- A second `seed_keys.py` run leaves exactly 3 keys in the database.
- From `lt-edge`, only the proxy's HTTPS ports are reachable.

**Phase 0 results (2026-12-11, this machine)**

| Check | Result |
|---|---|
| Operator: `up -d` → `wait_healthy.py` → `seed_keys.py` | Both instances healthy over HTTPS within 5 s; the CA and keys written to `handoff/`; the database holds exactly 3 keys after a re-run (3 removed, 3 added) ✓ |
| Tester, from this machine (`LT_ENV_FILE=…\handoff\handoff.env`) | **22 passed** in ~19 s |
| Tester, from the runner container on `lt-edge` (`runner\run.ps1`) | **22 passed**; `reports/junit.xml` written |
| Isolation, probed from `lt-edge` | `open.lt.test:8443` and `keys.lt.test:8444` reachable. `lt-open:5000`, `lt-keys:5000` and `redis:6379` don't resolve. From the host, ports 5000 and 6379 are closed |
| Test code | No `libretranslate` imports, no Docker or `ltmanage` calls in `lt_client/` or `tests/` |
| T0-05 | The server answers TLS 1.0 and 1.1 with a `protocol_version` alert. A client that can't offer the version skips instead of passing |
| Negative check | A target URL with nothing listening makes T0-02 fail, as it should |
| Redaction | Key values, `"api_key": "…"` fields and `api_key=` query values all come out as `<redacted>`; `repr(Settings)` contains no key |

**Observations from Phase 0**
- *Operator side:* the local `libretranslate:en-fr` image can't use its own entrypoint (CRLF line endings in `scripts/entrypoint.sh`), so by default the instances run without gunicorn. *Update 2026-12-14:* `environment/docker-compose.gunicorn.yml` runs the image's own entrypoint with the carriage returns stripped: gunicorn, 4 workers per instance. CI uses it, so CI now matches how the official image runs.
- *API:* every response carries `Access-Control-Allow-Origin: *` together with `Access-Control-Allow-Credentials: true`. Browsers reject this pair for credentialed requests. It's recorded as code-review note H15 and will be an *observe* case in Phase 1.

**Base image pinned (2026-12-15)**

CI used to build from `libretranslate/libretranslate:latest`. It now builds from
`v1.11.0@sha256:0fc2e45e252c…`, set in `.github/workflows/blackbox.yml` and
`environment/image/en-fr.Dockerfile`. Moving to a new release means changing both in one PR.

*What `:latest` had been doing.* The server under test changed with no change in this repo:

| When | Image | How it ran |
|---|---|---|
| Live API validation (F1–F18) | upstream `main` at `343d953`: 1.10.0 plus UI translations, before the #1042 fix | one process |
| Local suite runs | 1.10.0 (local `libretranslate:en-fr`) | one process, later gunicorn |
| CI up to 2026-12-11 | `latest` = 1.10.0 | one process |
| CI on 2026-12-14 (PR #1 to PR #4) | `latest` = 1.11.0, build `sha256:21202863c71d…` | one process, then gunicorn |
| CI from now on | `v1.11.0`, build `sha256:0fc2e45e252c…` | gunicorn, 4 workers |

Upstream pushed 1.11.0 twice: the `v1.11.0` tag and `latest` point to different builds. The pin
follows the release tag, so it isn't the exact build the 2026-12-14 runs used.

*What changed upstream from 1.10.0 to 1.11.0.* No API change. One code change:
`libretranslate/main.py` loads the app only in `main()`, not on import. That fixes upstream
issue #1042: gunicorn's master imported the app, and a worker restarted by `--max-requests 250`
hung on exit until `--timeout` (2400 s) ran out. The rest is Hungarian and Serbian UI
translations and an upstream unit test.

*Why that matters here.* The gunicorn mode recycles each worker every 250 requests. Going by the
upstream issue, on 1.10.0 every recycle takes one of the 4 workers away for up to 40 minutes, so a
long or repeated run slows down and then stops answering. (Not reproduced here: no run so far
sent enough requests.) The local `libretranslate:en-fr` image is still 1.10.0. Rebuild it before
using the gunicorn mode locally:

```powershell
docker build -f environment/image/en-fr.Dockerfile -t libretranslate:en-fr environment/image
```

*Rerun on the pinned image (CI, 2026-12-15).* Both instances run 4 gunicorn workers.

| Run | Result | Same as before the pin? |
|---|---|---|
| Default suite | 32 passed, 3 deselected, 16 xfailed | yes |
| `-m ratelimit` | 3 xfailed (F1, F11, F12) | yes |

Every finding is still there in 1.11.0: no xfail turned into a pass.

**Phase 0 test review (2026-12-14)**

The tests were rewritten to read plainly: one docstring per test saying what it checks, named helpers (`negotiated_tls_version`, `context_offering_only`), and hyphenated case IDs (`[TLS1.0]`, `[missing-url]`) that can be selected on the command line. Changes in what is tested:

- **Removed:** the end-to-end T0-01 check that started a second pytest run with an `http://` URL. The same rule is covered by the direct `load_settings` cases.
- **Added:** `T0-05 tls_1_2_is_accepted` (a TLS 1.2-only client gets in) and `T0-01 base_url_without_host_is_rejected`. Both were added because a mutant survived without them (below).
- Phase 0 now has **23 tests**.

*Flakiness.* 50 runs in the runner container and 35 runs on this machine with the test order shuffled by seed (seeds 1–25 and 101–110, with a 21-test and then the final 23-test suite): every run passed, no test changed outcome.

*Mutation check.* Each server mutant is a deliberately broken proxy config, loaded with `caddy reload` while the suite runs in the runner container. Each code mutant is one edit to `lt_client/config.py`, checked against the T0-01 tests. A mutant is killed when at least one test fails.

| Mutant | Killed by |
|---|---|
| M01 `/health` returns 503 (open) | T0-02, T0-03, T0-07 |
| M02 `/health` body is not `{"status": "ok"}` | T0-02 |
| M03 `/health` returns 503 (keys) | T0-02, T0-07 (keys) |
| M04 `Access-Control-Allow-Origin` removed | both T0-06 |
| M05 preflight doesn't allow `POST` | T0-06 preflight |
| M06 preflight doesn't allow `Content-Type` | T0-06 preflight |
| M07 / M08 JSON served as `text/html` (open / keys) | T0-02, T0-07 |
| M09 certificate for the wrong host name | T0-02, T0-03, T0-05, T0-06, T0-07 |
| M10 certificate from a different CA | T0-02, T0-05, T0-06, T0-07 |
| M11 plain HTTP instead of HTTPS on 8443 | T0-02 … T0-07, including T0-04 |
| M12 TLS 1.2 switched off (TLS 1.3 only) | `T0-05 tls_1_2_is_accepted` (**survived** before that test existed) |
| C1 `http://` accepted as well as `https://` | T0-01 |
| C2 URL scheme not checked | T0-01 |
| C3 missing base URL not reported | T0-01 |
| C4 broken TOML not turned into a `ConfigError` | T0-01 |
| C5 `https://` without a host accepted | `T0-01 base_url_without_host_is_rejected` (**survived** before that test existed) |

Result: 17 of 17 mutants killed. Not testable with this environment: TLS below 1.2 (Caddy can't be configured to offer it) and a 200 for plain HTTP on the HTTPS port (Caddy always answers 400). T0-05 legacy and T0-04 stay as guards for other proxies.

*Timing risk found.* From this machine a run takes ~17 s against ~0.2 s in the container. `localhost` resolves to `::1` first, the proxy only listens on `127.0.0.1`, so each new connection waits ~2 s before falling back to IPv4. Tests pass, but an `LT_TIMEOUT` under ~3 s would make host runs fail at random. Publishing the ports on `[::1]` too, or using `127.0.0.1` with a matching certificate name, would remove the delay.

---

### Findings as tests (`tests/test_05_findings.py`)

**Objective.** Keep every finding from the live API validation ([`early-validation/API_VALIDATION.md`](../early-validation/API_VALIDATION.md), F1–F18) under automated watch, through the public API only.

**How the results read.**
- *passed*: the requirement holds on this environment.
- *xfailed*: a known defect, still reproducing. Each such test carries `known_defect("F<n>", "<what happens>")`, a strict `xfail`.
- *XPASS*: the defect stopped reproducing. Strict mode turns it into a failure, so someone removes the marker and updates the finding.
- Expected results are gateway requirements (**G**) or the published description (**P**), never the code. Findings that need a decision say so.

**Map** (checked 2026-12-14 against `libretranslate:en-fr` built from the published image)

| Finding | Test(s) | Expected | Source | On this environment |
|---|---|---|---|---|
| F1 batch cost not counted | `F1_batches_count_against_the_key_quota` (`ratelimit`) | A 5/min key gets ≤ 5 texts per minute | G | xfail: 31 texts accepted |
| F2 cache skips the key's char limit | `F2_cached_text_still_obeys_the_key_char_limit` | Cached text over 50 chars still 400 for the char50 key | P | **passes**: not reproduced on this image (guard) |
| F3 rate limits per worker | – | – | – | Not testable here: one process, Redis storage |
| F4 anonymous access with keys on | `F4_keyless_request_is_refused_…`, `F4_…_from_the_allowed_origin_is_served` | Keyless refused; allowed Origin served | P | passes (the environment requires keys) |
| F5 flood ban blocks valid keys | – | – | – | Not testable here: the flood instance has no keys |
| F6 key service down = invalid key | – | – | – | Not testable here: no remote key service |
| F7 downloads unauthenticated, URL from `Host` | `F7_translated_file_cannot_be_downloaded_without_a_key`, `F7_download_link_ignores_a_client_sent_host` | 401/403 without a key; link on the published host | G | xfail (download works without a key); host part passes (the proxy overwrites `X-Forwarded-Host`) |
| F8 key only in body or query | `F8_api_key_is_accepted_in_a_header` ×2, `F8_api_key_in_the_url_is_refused` | Header accepted; URL key refused | G | xfail ×3 |
| F9 keys in metrics labels | `F9_metrics_do_not_expose_api_keys` ×2 | No key in `/metrics` | G | passes (metrics off) |
| F10 bad types → 500 | `F10_wrong_json_types_get_a_400` ×4, `F10_downloading_a_missing_file_gets_a_404` | 400 / 404 with the error envelope | G | xfail ×5 |
| F11 no rate-limit headers | `F11_rate_limited_response_says_when_to_retry` (`ratelimit`) | 429 with `Retry-After` | G | xfail |
| F12 failed requests use quota | `F12_failed_requests_do_not_use_up_quota` (`ratelimit`) | Failures don't count | **Open decision** | xfail. If counting failures is wanted, delete this test |
| F13 char limit per text | `F13_char_limit_applies_to_each_text_…`, `F13_one_text_at_the_char_limit_is_accepted`, `F13_one_text_over_the_char_limit_is_refused` | Per text, as published: N accepted, N+1 refused | P | passes |
| F14 no body size limit | `F14_oversized_request_body_is_refused` | 2 MB body → 413 | G | xfail |
| F15 key changes take 30 s | – | – | – | Not testable black-box: needs `ltmanage` on the operator side |
| F16 inconsistent errors | `F16_routing_errors_use_the_json_error_format` ×2, `F16_missing_api_key_is_a_401` | JSON 404/405; 401 for a missing key | G | xfail ×3 |
| F17 invalid CORS | `F17_wildcard_origin_is_not_combined_with_credentials`, `F17_preflight_allows_an_api_key_header` | No `*` + credentials; `X-API-Key` allowed | G | xfail ×2 |
| F18 non-JSON body ignored | `F18_unsupported_content_type_gets_a_415` | 415 | G | xfail |
| **F19 (new)** links are `http://` under gunicorn | `F7_download_link_ignores_a_client_sent_host` | Download link on the published `https://` host | P | Found 2026-12-14 when CI switched to gunicorn: `LT_SSL` no longer sets the link scheme; gunicorn only takes `https` from the proxy's `X-Forwarded-Proto` if it trusts the proxy. Fixed on the operator side with `FORWARDED_ALLOW_IPS` in `docker-compose.gunicorn.yml`; the test now passes in both modes |

Default run: **9 passed, 16 xfailed** in this file; `-m ratelimit` adds 3 xfailed (about 3 minutes: each waits for a fresh minute on the 5/min key).

**Keyless budget.** Every keyless request from the runner shares the keys instance's published budget (10 per minute per IP), across runs. Five tests send keyless requests, so the third run inside one minute used to fail both F4 tests with 429. `send_without_key()` now waits for a fresh minute when it sees a 429 and sends once more. A quick re-run can take a minute longer; it no longer fails.

*Flakiness.* 20 back-to-back runs in the runner container (which spends the keyless budget faster than anything else) and 6 runs on this machine in shuffled order: every run 32 passed, 16 xfailed. `-m ratelimit` 3 times: 3 xfailed each time. Every xfail was also run with `--runxfail` to check it fails at the intended assertion (a wrong status, HTML instead of JSON, a missing header), not because of a broken test.

*Mutation check.* Three kinds of mutant, each killed when at least one test fails:
- **Server faults** (proxy config loaded with `caddy reload`): a passing guard must fail.
- **"Fix" mutants**: the proxy imitates a fixed defect. The strict xfail must turn into a failure, so a fix is never missed.
- **Spec mutants**: a target file whose published limit disagrees with the server, both ways.

| Mutant | Killed by |
|---|---|
| S1 keys instance routed to the open instance (keys not enforced) | F2, F4 refused, F8 header ×2 (strict xfail) |
| S2 keys instance refuses every translation | F2, F4 allowed Origin, F8 URL key |
| S3 download links built from a client-controlled host | F7 host |
| S4 `/metrics` leaks an API key | F9 (keys) |
| X1 F7 fixed: downloads need a key | F7 download |
| X2 F8 fixed: a key in the URL is refused | F8 URL key |
| X3 F10 fixed: a missing file is a 404 | F10 missing file |
| X4 F14 fixed: bodies over 1 MB are refused | F14 |
| X5 F16 fixed: unknown paths get a JSON 404 | F16 404 |
| X6 F17 fixed: no `Allow-Credentials` with the wildcard origin | F17 credentials |
| X7 F17 fixed: the preflight allows `X-API-Key` | F17 preflight |
| X8 F18 fixed: `text/plain` bodies get a 415 | F18 |
| P1 published char limit lower than the server's (400 vs 500) | F13 over the limit |
| P2 published char limit higher than the server's (600 vs 500) | F13 at the limit (**would survive** without that test, which was added for this) |

Result: 14 of 14 killed. Not covered by a mutant, because the proxy can't imitate the fix: F10's wrong-type cases, F16 405 and 401, F8 header keys, and the rate-limit tests F1, F11, F12 (each was checked with `--runxfail` instead).

---

### Phase 1: Contract baseline (happy paths, schemas)

**Objective.** Pin down the shape of every successful response and of the error envelope. Confirm or correct the behaviour listed in §4 against a live instance.

**Schemas (`schemas/`).** JSON Schema 2020-12. Every schema uses `additionalProperties: false` wherever LibreTranslate's response is fixed, so an unexpected field (e.g. a leaked stack trace) fails the test.

| Schema | Shape |
|---|---|
| `health.json` | `{status: "ok"}` |
| `error.json` | `{error: string, minLength 1}`, nothing else |
| `languages.json` | array (≥1) of `{code: string, name: string, targets: string[]}` |
| `frontend_settings.json` | required: `charLimit` int, `apiKeys` bool, `keyRequired` bool, `filesTranslation` bool, `supportedFilesFormat` string[], `suggestions` bool, `frontendTimeout` int, `language.{source,target}.{code,name}` |
| `translate_single.json` | `translatedText` string; optional `alternatives` string[]; optional `detectedLanguage {confidence: number 0–100, language: string}` |
| `translate_batch.json` | `translatedText` string[]; optional `alternatives` string[][]; optional `detectedLanguage` array of the object above |
| `detect.json` | array (≥1) of `{confidence: number, language: string}` |
| `translate_file.json` | `{translatedFileUrl: string, format: uri}` |

**Cross-field checks** (things a schema can't express) live in `assertions.py`:
- The batch output is as long as the batch input.
- `len(alternatives) ≤ requested`.
- `detectedLanguage` is present **only** when `source=auto`.
- `translatedText` is non-empty when the input is non-empty.
- Every `targets` code in `/languages` is itself a listed language.

**Test cases (`tests/test_10_contract.py`)**

| ID | Case | Expected |
|---|---|---|
| C1-01 | `GET /health` | 200, `health.json` |
| C1-02 | `GET /languages` | 200, `languages.json`. The pair `LT_SOURCE_LANG → LT_TARGET_LANG` is listed |
| C1-03 | `GET /frontend/settings` | 200, `frontend_settings.json`. The reported values are logged and compared with the target file: reported `charLimit` must equal `limits.char_limit` |
| C1-04 | `GET /spec` | 200, `swagger: "2.0"`; `paths` contains `/translate`, `/detect`, `/languages`, `/translate_file`, `/suggest` |
| C1-05 | `POST /translate` JSON, single text | 200, `translate_single.json`, no `detectedLanguage` |
| C1-06 | Same, form-encoded | 200, same schema (JSON and form are equivalent) |
| C1-07 | Batch of 3 | 200, `translate_batch.json`, 3 outputs |
| C1-08 | `source=auto`, single and batch | `detectedLanguage` object (single) or array of the batch's length (batch) |
| C1-09 | `alternatives=2` | `alternatives` array, length ≤ 2, no entry equal to `translatedText` |
| C1-10 | `format=html`, input `<p>a <b>b</b></p>` | 200. The output has the same number of `<p>` and `<b>` tags (a structural check, not a text check). `alternatives` is `[]` |
| C1-11 | `POST /detect` | 200, `detect.json` |
| C1-12 | `POST /translate_file` with a small `.txt` | 200, `translate_file.json` |
| C1-13 | `GET` the `translatedFileUrl` from C1-12 | 200, non-empty body, `Content-Disposition` filename ends in `.txt` |
| C1-14 | Scheme and host of `translatedFileUrl` | `https://` and the same host:port as `LT_BASE_URL` (a service published as HTTPS must not hand out `http://` links) |
| C1-15 | One representative 400 (missing `q`) | 400, `error.json` |
| C1-16 | Same with `Accept-Language: es` | 400, still `error.json` (localised text, same shape) |
| C1-17 | `GET /translate` (405) and `GET /nope` (404) | Record the content type. Expected HTML (**H6**) |

**Exit criteria.**
- Every public endpoint has a schema and a passing happy-path test.
- Every §4 statement is marked *confirmed* or corrected in this file.

---

### Phase 2: Payload boundary validation

**Objective.** Show that every bad or edge-case input is rejected cleanly: the right 4xx, the error envelope, never a 5xx. Show that every configured limit holds at exactly the limit and fails just past it.

**Approach.**
- **The cases are data, not code.** `tests/cases/payload_cases.py` holds a list of `Case(id, endpoint, transport, body, expect_status, schema, requires, hypothesis)`. One parametrised test runs them all. Adding a case is one line.
- `transport` is `json`, `form` or `raw`. `raw` sends bytes and a `Content-Type` exactly as given.
- **Limits come from the spec.** Bodies are built by `make_text(n, alphabet="ascii"|"emoji"|"cjk"|"combining")`. `N`, `B` and `A` are read from the `spec` fixture (the target file); a case whose limit isn't published is skipped with "limit not published".

**2A: Required fields** (`/translate`; JSON and form each)

| ID | Case | Expected |
|---|---|---|
| P2-01…03 | `q` / `source` / `target` missing | 400 |
| P2-04…06 | Each set to `null` (JSON) | 400 |
| P2-07…09 | Each set to `""` | 400 |
| P2-10 | `/detect` with no `q` | 400 |

**2B: Wrong types** (JSON)

| ID | Field = value | Expected |
|---|---|---|
| P2-11 | `q = 123` | 400 (**H2**: likely 500) |
| P2-12 | `q = {}` / `true` | 400 (**H2**) |
| P2-13 | `q = []` | 400 |
| P2-14 | `q = [1, 2]` / `["a", null]` / `[["a"]]` | 400 (**H8**) |
| P2-15 | `source = 123` / `["en"]` | 400 |
| P2-16 | `alternatives = "abc"` | 400 (**H1**: likely 500) |
| P2-17 | `alternatives = "2"` | 200 (a numeric string is accepted) |
| P2-18 | `alternatives = 2.7` / `true` | Record the result; must not 5xx |
| P2-19 | `alternatives = -1` | 200, clamped to 0, no `alternatives` key |
| P2-20 | `format = "pdf"` / `123` | 400 |
| P2-21 | `glossary = "not json"` / `[]` / `{"a": 1}` | 400 |

**2C: Body & encoding**

| ID | Case | Expected |
|---|---|---|
| P2-22 | `Content-Type: application/json`, body `{"q":` | 400 |
| P2-23 | JSON body `[]`, `"x"`, `1` | 400 "Invalid JSON format" |
| P2-24 | `Content-Type: application/json`, empty body | 400 |
| P2-25 | JSON body with `Content-Type: text/plain` | 400 (treated as form → missing `q`) |
| P2-26 | `multipart/form-data` with the same fields | 200 |
| P2-27 | JSON with a UTF-8 BOM | Record the result; must not 5xx |

**2D: Character limit** (`N = spec.char_limit`)

| ID | Case | Expected |
|---|---|---|
| P2-30 | ASCII length `N-1`, `N` | 200 |
| P2-31 | ASCII length `N+1` | 400 |
| P2-32 | `N` emoji (4-byte UTF-8, 1 code point each) | 200: the limit counts code points, not bytes |
| P2-33 | `N+1` emoji | 400 |
| P2-34 | `N/2` × `"é"` (combining, 2 code points each) | 200 at exactly `N`; one more → 400 |
| P2-35 | Batch where one item is `N+1` | 400 for the whole request |
| P2-36 | Form: text with CRLF line breaks that is `N` code points after CRLF→LF | 200 (form is normalised) |
| P2-37 | The same text as JSON | 400: JSON isn't normalised. Documents the inconsistency |

**2E: Batch limit** (`B`)

| ID | Case | Expected |
|---|---|---|
| P2-40 | `B` items | 200, `B` outputs |
| P2-41 | `B+1` items | 400 |
| P2-42 | `["", ""]` | Record the result; must not 5xx |

**2F: Alternatives limit** (`A`)

| ID | Case | Expected |
|---|---|---|
| P2-45 | `alternatives = A` | 200, `len ≤ A` |
| P2-46 | `alternatives = A+1` | 400 |
| P2-47 | `alternatives = 10**9` | 400 if a limit is set. With no limit, record the latency and check there's no 5xx |

**2G: Glossary** (code constants: 200 entries, 200 characters per term)

| ID | Case | Expected |
|---|---|---|
| P2-50 | 200 entries | 200 |
| P2-51 | 201 entries | 400 |
| P2-52 | Term of 200 characters | 200 |
| P2-53 | Term of 201 characters | 400 |
| P2-54 | Empty or whitespace-only term or value | 400 |
| P2-55 | Glossary sent as a JSON string in form data | 200 |

**2H: Languages**

| ID | Case | Expected |
|---|---|---|
| P2-60 | `source = "xx"` / `target = "xx"` | 400 |
| P2-61 | A valid code that isn't loaded (`de` with `LOAD_ONLY=en,es,fr`) | 400 |
| P2-62 | `target = "auto"` | 400 |
| P2-63 | `source == target` | Record the result; must not 5xx |
| P2-64 | Upper case `EN` | Record the result; must not 5xx |

**2I: Oversized & abusive bodies**

| ID | Case | Expected |
|---|---|---|
| P2-70 | 5 MB `q` | 400 quickly (char limit) **or**, with no limit, record the status and latency. 413 is expected and absent (**H3**) |
| P2-71 | 5 MB JSON with 10,000 extra fields | Must not 5xx; record the latency |
| P2-72 | JSON nested 10,000 levels deep | 400 (**H10**: may be 500) |
| P2-73 | 1,000 query-string parameters on a form POST | Must not 5xx |

**2J: File endpoints**

| ID | Case | Expected |
|---|---|---|
| P2-80 | `/translate_file` with no `file` part | 400 |
| P2-81 | Empty filename | 400 |
| P2-82 | `.exe` extension | 400 "format not supported" |
| P2-83 | 0-byte `.txt` | Must not 5xx |
| P2-84 | Filename `../../x.txt` | 200; the download name has no path separators (`secure_filename`) |
| P2-85 | `GET /download_file/..%2F..%2Fetc%2Fpasswd` and variants | 400 or 404, never 200 with content |
| P2-86 | `GET /download_file/<random-uuid>.txt` | 404 (**H7**: likely 500) |

**Exit criteria.**
- About 80 cases run in under 3 minutes.
- No 5xx that isn't a documented strict xfail.
- Every "record the result" case has its observed behaviour written into §4.

---

### Phase 3: API key enforcement (`lt-keys` instance)

**Objective.** Prove that keys are enforced on every protected endpoint, that bad keys are rejected safely, and that per-key limits override the global ones.

**Precondition.** The module skips unless the target publishes a keys instance (`urls.keys`) with `keys_instance.key_required = true`. Phase 3 also checks that the server reports the same (`apiKeys` and `keyRequired` true).

**Test cases (`tests/test_30_auth.py`)**

| ID | Case | Expected |
|---|---|---|
| A3-01 | Valid key in the JSON body | 200 |
| A3-02 | Valid key as a form field | 200 |
| A3-03 | Valid key in the query string of a **form** POST | 200 |
| A3-04 | Valid key in the query string of a **JSON** POST | 400 (key ignored, **H13**) |
| A3-05 | `Authorization: Bearer <valid key>`, no body key | 400. Header auth isn't supported (**H13**, gap) |
| A3-06 | No key | 400, `error.json` (no 401: **H5**) |
| A3-07 | `api_key = ""` | 400 (treated as missing) |
| A3-08 | Random UUID that isn't in the DB | 403, `error.json` |
| A3-09 | 10 kB key | 403, not 5xx |
| A3-10 | Key `' OR '1'='1' --` | 403 (lookups are parameterised) |
| A3-11 | Valid key with spaces before or after | 403. Keys aren't trimmed; recorded as behaviour |
| A3-12 | Valid key in upper case | 403 (keys are case-sensitive) |
| A3-13 | `api_key = 123` / `["k"]` / `{}` (JSON) | 403 or 400 (**H9**: list/object likely 500) |
| A3-14 | Every 4xx body above | Does not contain the submitted key value |
| A3-15 | `LT_KEY_CHAR50`: 50 characters / 51 characters | 200 / 400, while the global limit is 500 |
| A3-16 | `/detect` and `/translate_file` with no key / an invalid key | 400 / 403, the same as `/translate` |
| A3-17 | `/health`, `/languages`, `/frontend/settings` with no key | 200 |
| A3-18 | `/download_file/<name>` from a keyed translation, fetched with no key | Record the result. Expected 200 (**H7**: not protected) |
| A3-19 | No key, `Origin: https://allowed.example` | 200: the keyless path is allowed by origin |
| A3-20 | No key, `Origin: https://evil.example` | 400 |
| A3-21 | A19 sent by a non-browser client | 200 proves `Origin` can be forged (**H14**). Recorded as a finding, not a failure |
| A3-22 | *(operator-assisted, not in the suite)* The operator revokes a key on request, then the tester polls it every 5 s | 403 within the revocation delay the operator publishes. The suite can't revoke keys itself, so this is a manual procedure written up in Phase 3 |

**Exit criteria.**
- The auth matrix is green or a documented xfail.
- The 400-vs-401, header-auth and Origin findings are written into §4 with the observed responses.

---

### Phase 4: Rate limits & flood protection (opt-in)

**Objective.** Prove that throttling works at exact, predictable counts, and record the gaps that matter to enterprise clients (headers, concurrency, per-endpoint buckets).

**Mechanics.**
- Every test in this module runs **one at a time** (no `pytest-xdist`; a session lock if it is ever enabled).
- A `QuotaTracker` fixture remembers when each key or IP was last used. Before a test starts, it sleeps until 61 s have passed since then, so every test begins with a full moving window. This makes the module slow, about 1 minute per test, so it runs nightly.
- Counting is strict: each test sends exactly `limit + 1` requests and checks that response `limit + 1` is the 429.

**Test cases (`tests/test_40_ratelimit.py`, marker `ratelimit`)**

| ID | Case | Expected |
|---|---|---|
| R4-01 | `LT_KEY_LOW_RPM` (5/min): 6 × `/translate` | 1–5 → 200; 6 → 429, `error.json` |
| R4-02 | Headers on the 429 from R4-01 | `Retry-After` / `X-RateLimit-*` should be there; probably missing (**H4**, xfail) |
| R4-03 | 3 bad requests (400) + 2 valid, then 1 more | 400,400,400,200,200 then 429. Failed requests count too |
| R4-04 | One batch of 5 items, then 1 single request | 200 then 429 (a batch costs `len(q)`) |
| R4-05 | After R4-01, `LT_KEY_STANDARD` | 200 (keys have separate buckets) |
| R4-06 | After R4-01, `/health`, `/languages`, `/frontend/settings` with the throttled key | 200 (exempt endpoints) |
| R4-07 | After R4-01, `/detect` with the throttled key | Record the result; expected 200 (**H12**: per-endpoint buckets) |
| R4-08 | *(`slow`)* After R4-01, wait 61 s, then send again | 200 (the window recovers) |
| R4-09 | Keyless (allowed `Origin`), `LT_REQ_LIMIT=10`: 11 requests | 1–10 → 200; 11 → 429 (limited by IP) |
| R4-10 | As R4-09, but each request sends a different spoofed `X-Forwarded-For` | Still 429 at 11 (G: a client must not choose its own rate-limit identity). If the limit is bypassed, the deployment's proxy setup is a finding for the operator |
| R4-11 | 20 concurrent requests with `LT_KEY_LOW_RPM` after a full reset | Number of 200s ≤ 5. **H11**: may be higher, because the cost is counted only after each request |

**Flood test cases (`tests/test_50_flood.py`, marker `flood`, `lt-flood` profile, needs `LT_ALLOW_DESTRUCTIVE=true`)**

| ID | Case | Expected |
|---|---|---|
| F4-01 | `LT_REQ_LIMIT=2`, threshold 2: requests 1–2 | 200 |
| F4-02 | Requests 3 and 4 | 429, 429 (2 violations) |
| F4-03 | Request 5 | **403** `error.json`: banned |
| F4-04 | Banned IP calls `/health` and `/languages` | 200 (exempt endpoints still work) |
| F4-05 | Banned IP, `/detect` | 403 (the ban covers every protected endpoint) |
| F4-06 | *(`slow`, nightly only)* Ban lifts | 200 again after the scheduler forgives the IP. It runs every 10 min and removes 1 violation each time, so ~20–30 min with threshold 2. Teardown restarts `lt-flood` so a ban never carries over between runs |

**Exit criteria.**
- R4-01, R4-03 and R4-09 give the same counts in 5 back-to-back runs.
- Findings H4, H11 and H12 are written into §4 with the observed numbers.
- The flood module can't run against `lt-open` or `lt-keys`: it checks the base URL port/profile and refuses.

---

### Phase 5: Reporting, CI & hand-off

**Objective.** Make the suite run in CI without supervision, and make its result readable by people who won't open pytest output.

**Deliverables**

| Item | Details |
|---|---|
| Reports | `reports/junit.xml` and `reports/report.html` (pytest-html) |
| `reports/findings.md` | Written by a `pytest_terminal_summary` hook in `lt_client/report.py`. Lists every strict xfail (H-ID, case ID, observed status), every capability-based skip (so "skipped because no char limit" is visible), and every "record the result" observation |
| Server logs | Not collected by the suite (it has no access). In CI the operator stage saves `docker compose logs` as its own artifact |
| CI workflow | `.github/workflows/blackbox.yml`, or the same steps in the internal pipeline. Jobs below |
| `README.md` | Under one page: what it is, the §3 steps, how to point it at a hosted environment, and how to read `findings.md`. Links to this PLAN.md for design |

**Built so far (2026-12-15).** Three GitHub Actions workflows in `.github/workflows/`. Each builds `libretranslate:en-fr` from the pinned base image, starts the environment in gunicorn mode (4 workers per instance), seeds keys for that run only (masked in the log), runs the suite through `runner/run.sh` on `lt-edge`, uploads `reports/`, prints the service logs on failure and always runs `down -v`.

| Workflow | Trigger | What it runs | Report artifact |
|---|---|---|---|
| `blackbox.yml` | Push to `main`, every pull request, by hand (inputs: `base_image`, `pytest_args`), and called by other workflows | Default markers. Also checks that `lt-open` and `lt-keys` each run 4 gunicorn workers | `blackbox-report` (JUnit) |
| `nightly-ratelimit.yml` | Every night at 03:17 UTC (from `main` only), and by hand | Calls `blackbox.yml` with `-m ratelimit` | `ratelimit-report` |
| `random-order.yml` | By hand (inputs: `runs` 1–20, `bucket`, `base_image`, `pytest_args`) | The suite `runs` times, each in a new random order with its own seed. Redis is flushed between runs. `summarize_runs.py` writes `summary.md` / `summary.json` and the job summary, and lists every test that both passed and failed | `random-order-report` (summary + JUnit and HTML per run) |

Not built yet: `findings.md`, the `flood` and `slow` groups in the nightly job, and the hosted job. The planned jobs:

**CI jobs (plan)**

| Job | Trigger | Steps | Budget |
|---|---|---|---|
| `blackbox-default` | Push / PR in this repository, and on demand when LibreTranslate changes | **Operator stage** (`environment/`): `compose up -d` → `wait_healthy.py` → `seed_keys.py` → hands `environment/handoff/` to the next stage. **Test stage** (`blackbox-tests/`): `runner/run.sh <handoff>` (default markers) → upload `reports/`. Then the operator stage runs `compose down -v` (always) | < 15 min |
| `blackbox-nightly` | Schedule | As above, plus `-m "ratelimit or slow"`, then `--profile flood up` and `-m flood` with `LT_ALLOW_DESTRUCTIVE=true` | < 60 min |
| `blackbox-hosted` | Manual, with a target-name input | No operator stage. The handoff (keys, CA) comes from CI secrets, `LT_TARGET` from the input. Default markers only, unless an input explicitly enables `ratelimit` | < 10 min |

- **Model cache.** *Superseded:* the models are installed into the image at build time (`environment/image/en-fr.Dockerfile`), because the services' internal network can't download them. CI builds that image on every run. Caching its layers is still open if the build gets slow.
- **Secrets.** Keys are generated fresh for each local or CI run and never stored. For the hosted job they come from CI secrets and are masked in the logs.

**Exit criteria.**
- One command (or one CI run) goes from nothing to `findings.md` in under 15 minutes with a warm model cache.
- A deliberately broken build (e.g. `--char-limit` removed from `lt-open`) shows up as clear skips in `findings.md`, not as silent passes.

---

## 7. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Model download makes first start slow (and can fail offline) | Models (en, fr only) installed into the `libretranslate:en-fr` image at build time, so start-up downloads nothing; `LT_LOAD_ONLY=en,fr`; generous health-wait timeout (`wait_healthy.py`: 15 min by default, 5 min in CI) |
| Moving-window limits make tests depend on order | Rate-limit tests wait for the window to clear at the start, run serially (no `pytest-xdist` for that marker), and use dedicated keys |
| A response cache in front of the limit checks could let a cached over-limit text through (see code-review notes) | Ask the operator to publish whether caching is on. If it is, add one P-tagged test: an over-limit text is rejected even after the same text was translated before |
| Error messages are localised | Assert only the envelope schema; pin `Accept-Language: en` for readable logs |
| Hosted env limits differ from local | Each deployment has its own target file; tests skip, not fail, when a limit isn't published |
| Rate-limit/flood runs against shared infra | Opt-in markers; the suite refuses `-m flood` unless `LT_ALLOW_DESTRUCTIVE=true` |
| Secrets leaking into logs | Keys only in the handoff or `.env.local` (both git-ignored); the handoff is mounted read-only in the runner; the client redacts `api_key` from failure output |

---

## 8. Production troubleshooting: intermittent 500s while CI is green

**Scenario.** A production alert fires: users get intermittent HTTP 500 errors, but CI is green.

### Step 1: Contain first, diagnose second

Stop the damage before looking for the cause. Find where the errors cluster: **region, cluster, node, pod or version**. For LibreTranslate, also check **endpoint, API key and request shape**. If most 500s come from one place (say Canada and not the US), act on that place:

| Errors cluster in… | Contain by… |
|---|---|
| One region or cluster | Failing traffic over to a healthy region |
| One node or pod | Draining it (cordon + evict) |
| One version | Rolling back |
| One client or API key | Throttling that key and contacting the client (see step 4) |

### Step 2: Ask what changed

- A **deploy** (image, dependencies)
- A **config change** (limits, `LT_*` variables, proxy timeouts)
- A **feature flag**
- **New pods** from the autoscaler: cold workers, fresh model loads, more Redis connections
- A **model update** (`LT_UPDATE_MODELS`)

### Step 3: Read the signals, in this order

| # | Signal | What to look for | LibreTranslate specifics |
|---|---|---|---|
| 1 | **Load balancer / ingress logs** | The status split. **500** = the app failed; **502 / 504** = the proxy gave up waiting | The image's gunicorn timeout is 2,400 s, longer than most proxy timeouts. A slow translation usually shows up as a 504 at the proxy, not a 500 |
| 2 | **Kubernetes events** | Restarts, `OOMKilled`, failed probes, evictions | Every worker loads every model. Memory grows with workers × language pairs (one process with en↔fr alone measured about 410 MB) |
| 3 | **Pod logs** | Timeouts, tracebacks, "Cannot translate text" | gunicorn recycles each worker after 250 requests (`--max-requests 250`). Errors that bunch around recycles point at worker start-up or model loading |
| 4 | **CPU and memory** | Saturation, memory climbing until a kill | See 2: memory is the usual limit, not CPU |
| 5 | **Redis** | Latency spikes, connection errors, failover events | Rate-limit counters live in Redis, and limiter errors aren't swallowed. A Redis blip becomes a **500 on every rate-limited endpoint**, while `/health` (exempt) stays 200. **Health checks stay green while users fail** |
| 6 | **API key backend** | Errors reaching the key store | Usually rules itself out: an unreachable remote key service makes keys look invalid (**403**), not 500 |
| 7 | **App metrics** (`--metrics`, Prometheus) | 500 rate by endpoint and client | `libretranslate_http_request_duration_seconds` is labelled by `endpoint`, `status`, `request_ip` and `api_key`. It shows at once whether the 500s come from everyone or from one client |

### Step 4: If the 500s follow one client, suspect the input

"Intermittent" doesn't always mean infrastructure. Some request shapes probably make LibreTranslate return a 500 on every attempt: a non-numeric `alternatives`, a non-string `q`, a batch with non-string items, an `api_key` sent as a list, very deeply nested JSON (code-review notes **H1, H2, H8, H9, H10**). If one client sends those now and then, it looks intermittent from the outside. Pull that client's failing request bodies from the logs (redacting keys) and replay them in staging. Phase 2 of this suite covers exactly these inputs.

### Why CI is green

| CI | Production |
|---|---|
| One replica per instance, 4 gunicorn workers | Many pods, many workers, autoscaling |
| No real load, no concurrency | Bursts and concurrent requests (see **H11**: concurrent requests may slip past the rate limit) |
| Fresh Redis, always up | Shared Redis with latency, failovers and connection limits |
| Few requests per run, so workers rarely if ever recycle | Workers restart every 250 requests and reload models |
| Inputs the suite chose | Whatever clients send, including the shapes in step 4 |
| No load balancer timeouts in the path | Proxy and load balancer timeouts shorter than gunicorn's |

### Step 5: Reproduce safely

- **In staging (preferred):** run production-like load with the same replica count, a real proxy in front, and Redis shared between pods. Replay a sample of real request shapes. Phase 4's concurrency case (R4-11) is a starting point for the load.
- **In production (only if staging can't reproduce it):** send **tagged test requests**, using a dedicated API key and a marker header so they can be filtered out of dashboards and billing. Do it in a quiet window, at a low rate, and stop at the first sign of harm.
