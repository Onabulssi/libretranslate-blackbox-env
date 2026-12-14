# LibreTranslate API validation: live curl results

**Date:** 2026-12-11
**Code under test:** `main` at `343d953`, built locally into the image `libretranslate-local:test`
**Purpose:** check how the API actually behaves (endpoints, auth, rate limiting, status codes) before designing the internal multi-tenant translation gateway.

**Automated:** the findings below are checked on every run by [`blackbox-tests/tests/test_05_findings.py`](../blackbox-tests/tests/test_05_findings.py); the map of finding → test is in [PLAN.md](../blackbox-tests/PLAN.md#findings-as-tests-teststest_05_findingspy).
**Rechecked on release 1.11.0 (2026-12-15):** CI now pins this release. Every finding is still present; see [Base image pinned](../blackbox-tests/PLAN.md#base-image-pinned-2026-12-15).

Every result below comes from a real `curl` against a running container. The full output of each run is in [results/](results/). The scripts are in [scripts/](scripts/) and can be re-run (see [How to reproduce](#how-to-reproduce)).

---

## 1. Key findings

Severity is judged for use as an **internal multi-tenant gateway**, not for public LibreTranslate.

| # | Finding | Evidence | Severity |
|---|---|---|---|
| F1 | **Batch cost is not counted when it would go over the limit.** A key limited to 5 req/min translated **100 texts (10 batches of 10)** and still had its full 5 single requests left. Flask-Limiter pre-checks at cost 1, then deducts the real cost after the response. A moving-window `hit(cost=N)` is all-or-nothing: if N doesn't fit in the remaining window, nothing is recorded. | B.5c | **Critical** |
| F2 | **Translation cache skips the character limit and costs 1.** A key with a 50-char limit got a 315-char translation once another key had cached it. A cached batch of 3 counted as 1 request (5 cached batches went through on a 5/min key). The cache is shared by all keys. | B.2, B.3, B.5b | **High** |
| F3 | **Rate limits are kept per worker.** With 4 gunicorn workers and default `memory://` storage, a 5/min limit let through **20 of 40** requests (4×). | D | **High** |
| F4 | **Anonymous access works even with `LT_API_KEYS=true`.** Requests without a key get 200 under the per-IP limit. A key is only required with `under_attack` or the `require_api_key_*` options. | B.1, C.1 | **High** |
| F5 | **Flood bans are per IP and also block valid API keys.** Once an IP is banned, every request from it gets 403 "Too many request limits violations", including requests with a key and `/translate_file`. Behind a shared proxy or load balancer that means every tenant. | C.3 | **High** |
| F6 | **When the remote key service is down, every key is reported as invalid.** With `LT_API_KEYS_REMOTE` unreachable, any key gets **403 "Invalid API key"** instead of a 5xx. Clients can't tell an outage from a revoked key. | C.2 | **High** |
| F7 | **File downloads are unauthenticated, and the URL comes from the `Host` header.** `/download_file/<name>` returns any tenant's file without a key. `translatedFileUrl` uses whatever `Host` the client sent (`http://evil.example.com/download_file/...`). | A.7 | **High** |
| F8 | **The API key only works in the body or query string.** `Authorization: Bearer` and `X-API-Key` headers are ignored (the request is treated as anonymous). `?api_key=` works for form posts, which puts the key in URLs and access logs. | B.1 | **Medium** |
| F9 | **Raw API keys and client IPs are Prometheus labels.** For example, `api_key="<raw key>"` and `request_ip="::ffff:172.17.0.1"` appear on `/metrics`. This leaks secrets and creates unbounded label cardinality. | B.9 | **Medium** |
| F10 | **Bad input types cause 500s instead of 400s.** JSON `alternatives:"abc"`, `q:123`, `q:{...}`, `q:["Hi",5]`, and downloading a file that doesn't exist all crash. Tracebacks show `ValueError`, `AttributeError`, `TypeError` and `FileNotFoundError`. | A.3, A.7 | **Medium** |
| F11 | **No rate-limit headers.** 429 responses carry no `Retry-After` and no `X-RateLimit-*`. The body is only `{"error":"Slowdown: 3 per 1 minute"}`. | B.4 | **Medium** |
| F12 | **Failed requests use up quota.** Requests that fail with 400 (bad input, key required) still count against the limit. | B.6, C.3 | **Medium** (decide whether this is wanted) |
| F13 | **The character limit applies to each text, not the whole request.** With a 200-char limit, a batch of 3×150 chars (450 total) is accepted. Only `LT_BATCH_LIMIT` caps the item count. | B.2 | **Medium** |
| F14 | **No request body size limit.** A 2 MB JSON body is accepted and parsed (`MAX_CONTENT_LENGTH` is not set). File uploads are unbounded too. | A.8 | **Medium** |
| F15 | **Key changes take up to 30 s to apply.** A revoked key keeps working for up to 30 s. A newly created key that was tried before it existed is rejected for up to 30 s, because failed lookups are cached too. The cache is per worker. | B.8b, B.8c | **Low–Medium** |
| F16 | **Errors are inconsistent:** <br>• 404, 405 and 401 come back as **HTML**.<br>• "API key required" is a **400**, not a 401.<br>• Malformed JSON returns a generic Werkzeug message.<br>• Cache hits are serialized differently from fresh results (`á` escapes and `": "` spacing vs raw UTF-8). | A.3, A.4, B.9, C.1, B.3 | **Low** |
| F17 | **The CORS headers are invalid or too narrow.** `Access-Control-Allow-Origin: *` is sent together with `Allow-Credentials: true`, a combination browsers reject. `Allow-Headers` is only `Authorization, Content-Type`, so an `X-API-Key` header would fail preflight. `Allow-Methods: GET, POST` | A.4 | **Low** |
| F18 | **A `Content-Type` other than JSON or form means the body is ignored.** With `text/plain`, the request fails with "missing q parameter". | A.3 | **Low** |
| F19 | **Under gunicorn, download links are `http://` behind a TLS proxy.** `LT_SSL=true` sets the scheme only in the single-process server. Gunicorn takes it from `X-Forwarded-Proto`, but only from proxies listed in `FORWARDED_ALLOW_IPS` (default: localhost), so `translatedFileUrl` points at `http://`. Fix: set `FORWARDED_ALLOW_IPS` to the proxy's address. *Found 2026-12-14 by the black-box suite in gunicorn mode, not by these curl runs.* | `blackbox-tests` F7 host test | **Medium** |

**Found in the code but not tested live** (static review only):
- Setting `LT_HOURLY_REQ_LIMIT_MULTIPLIER` as an env var breaks the hourly limit: the value is a string, so `"60" * n` repeats the text (app.py:152).
- `MemoryStorage.inc_hash_int` records the first offence as 0, while Redis records 1.
- The `flood.report()` call after `abort()` can never run (app.py:389).
- A slow (rather than refused) remote key service would block a worker for up to 60 s per lookup.

---

## 2. Observed status codes

### 2.1 By endpoint

✅ = observed live. ◻ = possible according to the code, not triggered in these runs.

| Endpoint | 200 | 308 | 400 | 401 | 403 | 404 | 405 | 429 | 500 |
|---|---|---|---|---|---|---|---|---|---|
| `GET /health`, `/languages`, `/frontend/settings`, `/spec` | ✅ | | | | | | | exempt | |
| `GET /docs` | | ✅ to `/docs/` | | | | | | exempt | |
| `GET /`, `/js/app.js` | ✅ | | | | | ◻ when UI disabled | | exempt | |
| `GET /metrics` | ✅ with token | | | ✅ no or wrong token (HTML) | | ✅ when metrics off (HTML) | | exempt | |
| `POST /translate` | ✅ | | ✅ | | ✅ | | ✅ GET (HTML) | ✅ | ✅ bad types |
| `POST /translate_file` | ✅ | | ✅ | | ✅ banned | | | ◻ | ◻ any engine error (raw message leaked) |
| `GET /download_file/<f>` | ✅ (no auth) | | ◻ traversal check | | | ✅ encoded `/` (HTML) | | ◻ | ✅ missing file |
| `POST /detect` | ✅ | | ✅ | | ✅ | | | ✅ | |
| `POST /suggest` | ◻ when enabled | | ◻ | | ✅ disabled | | | ◻ | |
| Any unknown path | | | | | | ✅ (HTML) | | | |

### 2.2 Every trigger observed

| Code | Trigger (observed) | Response body |
|---|---|---|
| **200** | Successful translate, detect, file translate or download | JSON (`translatedText`, `detectedLanguage`, `alternatives`, `translatedFileUrl`) |
| **200** | Emoji-only text: echoed back unchanged with `confidence: 0` | `{"detectedLanguage":{"confidence":0.0,"language":"en"},"translatedText":"😀👍"}` |
| **200** | Cache hit (different JSON serialization) | `{"translatedText": "El zorro marrón..."}` |
| **308** | `/docs` redirects to `/docs/` | HTML |
| **400** | `q`, `source` or `target` missing | `{"error":"Invalid request: missing q parameter"}` |
| **400** | Unsupported or uninstalled language | `{"error":"xx is not supported"}` |
| **400** | Unsupported `format` | `{"error":"xml format is not supported"}` |
| **400** | JSON body is not an object | `{"error":"Invalid JSON format"}` |
| **400** | Malformed JSON, or a missing `file` field | `{"error":"The browser (or proxy) sent a request that this server could not understand."}` |
| **400** | Form `alternatives=abc` | `{"error":"Invalid request: alternatives parameter is not a number"}` |
| **400** | `alternatives` above `LT_ALTERNATIVES_LIMIT` | `{"error":"Invalid request: alternatives parameter must be <= 2"}` |
| **400** | Invalid glossary | `{"error":"Invalid request: glossary must be an object with at most 200 words up to 200 characters each"}` |
| **400** | Text over the char limit (key or global) | `{"error":"Invalid request: request (315) exceeds text limit (200)"}` |
| **400** | Batch over `LT_BATCH_LIMIT` (same message as the char limit) | `{"error":"Invalid request: request (4) exceeds text limit (3)"}` |
| **400** | Unsupported file extension | `{"error":"Invalid request: file format not supported"}` |
| **400** | No key while a key is required | `{"error":"Please contact the server operator to get an API key"}` |
| **401** | `/metrics` with no or wrong Bearer token | HTML |
| **403** | Unknown API key | `{"error":"Invalid API key"}` |
| **403** | Remote key service unreachable (any key) | `{"error":"Invalid API key"}` |
| **403** | IP flood-banned (even with a key) | `{"error":"Too many request limits violations"}` |
| **403** | `/suggest` while suggestions are disabled | `{"error":"Suggestions are disabled on this server."}` |
| **404** | Unknown route, `/metrics` while disabled, encoded path traversal | HTML |
| **405** | `GET /translate` | HTML, `Allow: OPTIONS, POST` |
| **429** | Over the minute, hour or day limit | `{"error":"Slowdown: 3 per 1 minute"}`, no `Retry-After` |
| **500** | JSON `alternatives:"abc"`, `q` as number, object or list containing a number | `{"error":"The server encountered an internal error..."}` |
| **500** | `/download_file/<missing>` | same generic 500 |

Never seen: **401** for API auth, **413** (no size limit), **503** (no overload or upstream-failure signal).

---

## 3. What each suite covered

### A. Defaults: `LT_THREADS=1`, no keys, no limits
Public endpoints, happy paths (JSON, form, auto-detect, batch, alternatives, HTML, glossary, pivot es→fr), every validation error, routing (405, 404, CORS preflight), `/detect`, `/suggest`, file translation and download, and a 2 MB body. → [results_a.md](results/results_a.md), [results_a2.md](results/results_a2.md)

### B. Keys, limits, cache and metrics
Container settings:
- `LT_API_KEYS=true`
- `LT_REQ_LIMIT=20`, `LT_CHAR_LIMIT=200`, `LT_BATCH_LIMIT=3`, `LT_ALTERNATIVES_LIMIT=2`
- `LT_TRANSLATION_CACHE=all`
- `LT_METRICS=true` with a token
- 1 worker

Covered: where the key is read from, per-key char limits, the cache bypass, per-key 429s, batch cost, quota used by failed requests, the anonymous per-IP limit, revocation lag, and metrics. → [results_b.md](results/results_b.md), [results_b2.md](results/results_b2.md), [results_b3.md](results/results_b3.md)

Highlights:
```
# B.4: key with 3/min
request 1..6 -> 200 200 200 429 429 429

# B.5c: key with 5/min, 10 batches of 10 distinct texts, then singles
200 200 200 200 200 200 200 200 200 200
then 6 single requests: 200 200 200 200 200 429

# B.8b: revocation
use K_REV -> 200 | removed, t=0s -> 200 | t=31s -> 403
```

### C. Key required, remote key service down, flood ban
Container settings: `LT_API_KEYS=true`, `LT_UNDER_ATTACK=true`, `LT_API_KEYS_REMOTE=http://127.0.0.1:9/check` (unreachable), `LT_REQ_LIMIT=2`, `LT_REQ_FLOOD_THRESHOLD=2`, 1 worker. → [results_cd.md](results/results_cd.md)
```
requests 1-2 -> 400 (key required)   requests 3-8 -> 429
then, with any API key -> 403 "Too many request limits violations"
```

### D. 4 workers, default limiter storage
Container settings: `LT_THREADS=4`, `LT_REQ_LIMIT=5`.
```
40 requests in a few seconds -> 200s: 20   429s: 20   (configured limit: 5)
```

---

## 4. Notes on method

- **Image.** Built from a clean LF export of `HEAD`. The working copy has `core.autocrlf=true`, which gives `scripts/entrypoint.sh` CRLF line endings and would break the container's bash entrypoint. Only en, es and fr models are included, to keep the image small (2 GB).
- **Encoding on Windows.** Git Bash re-encodes non-ASCII command-line arguments before curl sends them. The first `/detect` (`français`) and emoji runs were garbled by this. They were re-run with UTF-8 bodies sent from files (`--data-binary @file`), and those are the results reported here.
- **Cache contamination.** In suite B, the shared translation cache turned some first-run checks into cache hits. Those checks were re-run with unique texts (B.2b, B.5b, B.5c). The contaminated runs are kept in `results_b.md` because they show F2.
- **Docker networking.** All requests reach the container from one IP (`::ffff:172.17.0.1`), the same situation as running behind a shared internal proxy.

## How to reproduce

From Git Bash at the repo root:
```bash
# 1. Build the image from a clean LF export (does not touch the working tree)
mkdir -p /tmp/lt-src && git -c core.autocrlf=false archive HEAD | tar -x -C /tmp/lt-src
docker build -f /tmp/lt-src/docker/Dockerfile --build-arg with_models=true --build-arg models=en,es,fr \
  -t libretranslate-local:test /tmp/lt-src

# 2. Run the suites (each starts and removes its own container on ports 5001-5004)
bash gateway-validation/scripts/test_a.sh  > a.md
bash gateway-validation/scripts/test_b.sh  > b.md
bash gateway-validation/scripts/test_b2.sh > b2.md
bash gateway-validation/scripts/test_b3.sh > b3.md
bash gateway-validation/scripts/test_cd.sh > cd.md
```
Suites B and C take about 2–3 minutes each because they wait for the 1-minute rate-limit window and the 30-second key cache.
