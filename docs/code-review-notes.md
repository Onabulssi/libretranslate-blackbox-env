# Code-review notes (not test input)

These notes come from **reading the LibreTranslate source** (`libretranslate/app.py` and
friends, version 1.10.0) while planning the suite. They are hypotheses about where the
service might break, used to *choose* interesting test inputs.

They are **not** where the tests get their expected results. Expected results come only
from published sources (see PLAN.md §4): the target file, the public API description, and
general HTTP rules. When a test confirms one of these hypotheses, its xfail reason cites
the H-number here so the finding can be traced back.

## Behaviour seen in the source

Each line was found in the source. The suite does not assert these directly; see PLAN.md §4.

**Error envelope.** For codes 400/403/429/500, the error handlers return `{"error": "<string>"}` with `Content-Type: application/json` (`app.py:423-438`). The tests assert that this envelope exists and that `error` is a non-empty string. They don't check the message text, which is localised via Babel and changes with `Accept-Language`.

**Auth outcomes** (`access_check`, `app.py:334-392`), when `--api-keys` is on:

| Request | Expected |
|---|---|
| Valid key | 200 |
| Unknown / revoked key | **403** `{"error"}` |
| No key, and the server requires one (origin/secret/fingerprint/under-attack rule) | **400** `{"error"}` (not 401) |
| No key, server does not require one | 200, rate-limited by IP |
| Key sent in JSON body, form field, or query string of a form POST (`request.values`) | Accepted. With a JSON body, only the body is read (see hypothesis 13) |

Note: revoked keys may still work for up to **30 s** (local DB cache `max_cache_age=30`) or **600 s** (remote key DB). Revocation tests must wait out this window or document it as a known gap.

**Rate limiting** (`app.py:260-292`) uses Flask-Limiter with a moving window. It is keyed by **API key if one is present, otherwise client IP**:
- When the limit is exceeded: **429** `{"error": "Slowdown: …"}`.
- The cost is deducted for **every** request, including 400s (`deduct_when=True`). Invalid requests count toward the quota.
- `/health`, `/languages`, `/frontend/settings`, `/spec`, `/` are **exempt**.
- Flask-Limiter is not set up to send rate-limit headers, so there are probably no `X-RateLimit-*` or `Retry-After` headers. The suite will *record* whether they are present (an enterprise gap) and not fail on it.
- If `--req-flood-threshold N` is set, each 429 counts as a violation. After N violations the IP gets **403** "Too many request limits violations" on all protected endpoints, until the scheduler forgives it.

**Payload boundaries** (`/translate`, `app.py:735-832`):

| Input | Expected |
|---|---|
| Missing `q` / `source` / `target` | 400 |
| Body is valid JSON but not an object (`[]`, `"x"`, `1`) | 400 "Invalid JSON format" |
| Malformed JSON with `Content-Type: application/json` | 400 |
| `len(q) == char_limit` | 200; `char_limit + 1` → 400 |
| Batch `len(q) == batch_limit` | 200; `+1` → 400 |
| `alternatives == limit` | 200; `+1` → 400; `alternatives` negative → clamped to 0 (200) |
| Glossary: ≤200 entries, each term ≤200 chars | 200; 201 entries / 201-char term / non-string value → 400 |
| Unsupported `source`/`target` code, unsupported `format` | 400 |
| Form-encoded `q` with CRLF line endings | CRLF is normalised to LF before the limit is checked (form only, not JSON). Boundary test needed |
| Per-key `char_limit` | Overrides the global limit for that key (`LT_KEY_CHAR50`) |

## Hypotheses H1–H15

The phase that covers each one checks it. A confirmed one becomes a strict xfail whose reason cites the H-number, so a fix turns it green on purpose.
1. A JSON `alternatives` value that isn't a number (e.g. `"abc"`) is cast with `int()` at `app.py:739`, **outside** the `try`. It probably returns **500**, not 400.
2. A JSON `q` that is neither a string nor a list (e.g. `123`, `{}`) probably reaches `len()`/translation and returns **500**.
3. There's no `MAX_CONTENT_LENGTH`. A multi-MB body is not rejected with 413; it's only bounded per text by `char_limit`. The suite records the status and latency for a 5 MB body.
4. There are no `Retry-After` / rate-limit headers on 429 (see above).
5. Missing keys return **400** and invalid keys **403**. There's no 401 and no `WWW-Authenticate` header. This is documented behaviour, but it matters for enterprise clients that expect 401.
6. Only 400/403/429/500 get the JSON error envelope. **404 and 405** (e.g. `GET /translate`) come back as Flask's default **HTML** page.
7. `GET /download_file/<name>` for a file that doesn't exist reaches `open()` with no check, so it probably returns **500**, not 404. This endpoint also has no `access_check`, so a key isn't needed to download (the file names are random UUIDs).
8. A batch `q` with non-string items (e.g. `[1, 2]`) probably returns **500**.
9. An `api_key` sent as a JSON list or object is used as a cache key (`ExpiringDict.get`) and is unhashable, so it probably returns **500**.
10. A deeply nested JSON body (e.g. 10,000 levels) may hit Python's recursion limit and return **500**.
11. The rate-limit cost is deducted **after** the request runs (`deduct_when=True`). Concurrent requests may all pass the check before any of them is counted, so a burst could exceed the limit.
12. The cost is counted **per endpoint**: Flask-Limiter applies `default_limits` to each route separately. Using up the quota on `/translate` probably leaves `/detect` untouched.
13. If the key is in the query string of a **JSON** POST, it is ignored, because only the JSON body is read. The only supported places are the body or form fields. `Authorization: Bearer` isn't supported, so keys tend to end up in URLs and proxy logs.
14. The `Origin` rule is not authentication. Any non-browser client can set a matching `Origin` header and skip the key requirement.
15. Every response sends `Access-Control-Allow-Origin: *` together with `Access-Control-Allow-Credentials: true`. Browsers reject this pair for credentialed requests, and there is no origin allow-list. Seen live in Phase 0.
