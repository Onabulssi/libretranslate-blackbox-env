# LibreTranslate black-box HTTPS tests

A test suite that checks a **running** LibreTranslate service over HTTPS, using only its
public API and its published description. It never sees the server's code, containers or
configuration. It checks status codes, headers and JSON schemas, never translated text.

Design, test cases and status: [PLAN.md](PLAN.md).

## What the suite gets

| Input | What | Where |
|---|---|---|
| Target file | URLs and *published* limits of one deployment: the spec | `targets/<name>.toml`, picked with `LT_TARGET` (default `local`) |
| Handoff | CA certificate + API keys, from the operator | a folder with `handoff.env` (+ `root.crt`); `LT_ENV_FILE` points at it |

That's all. See [PLAN.md §4](PLAN.md) for where expected results may come from.

## Run against the local test environment

The environment is run by the operator side, in `../environment/` of this repository
(see its README). Once it's up and has written its `handoff/` folder:

From a container that can reach only the HTTPS proxy (the reference run):

```powershell
.\runner\run.ps1 -Handoff ..\environment\handoff
```

From this machine:

```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
```
```powershell
$env:LT_ENV_FILE = "..\environment\handoff\handoff.env"; .\.venv\Scripts\python -m pytest
```

Select one group with a marker, e.g. `-- -m transport` or `-- -m findings` (all markers
are listed in `pytest.ini`). Known defects are strict `xfail`: a run that is all passed and
xfailed is green; an XPASS fails the run, so a fixed defect gets noticed.

Opt-in groups (they deliberately trip limits; only with the operator's agreement):

```powershell
.\runner\run.ps1 -Handoff ..\environment\handoff -- -m ratelimit
```

CI runs `-m ratelimit` every night against a fresh environment
([`nightly-ratelimit.yml`](../.github/workflows/nightly-ratelimit.yml)).

To find tests that depend on running in a certain order, run the suite several times, each
in a different random order: start **Random-order repeat**
([`random-order.yml`](../.github/workflows/random-order.yml)) from the Actions tab and choose
how many runs. Its `random-order-report` artifact holds `summary.md` (each run's seed and
counts, and every test that failed in some runs and passed in others) plus each run's JUnit
and HTML report. Replay a run's order locally with its seed:

```powershell
.\.venv\Scripts\python -m pytest --random-order-bucket=global --random-order-seed=<seed>
```

## Run against another environment

1. Copy `targets/example-hosted.toml` to `targets/<name>.toml` and fill it in from that
   environment's documentation, not from its configuration.
2. Get a handoff folder (keys, and `root.crt` if it uses a private CA) from its operator.
3. Run `.\runner\run.ps1 -Handoff <folder> -Network bridge -Target <name>`, or on the
   host with `LT_TARGET=<name>` and `LT_ENV_FILE=<folder>\handoff.env`.

## Layout

| Path | Purpose |
|---|---|
| `targets/` | Published description per deployment |
| `tests/` | Test modules: `test_00_transport.py` (Phase 0), `test_05_findings.py` (findings F1–F18 from the live validation; known defects are strict `xfail`) |
| `lt_client/` | Config loading, HTTP client (no retries), assertions, key redaction |
| `schemas/` | JSON Schemas for response shapes |
| `runner/` | Container image, run scripts, and `summarize_runs.py` (report for repeated random-order runs) |
| `docs/code-review-notes.md` | Hypotheses from reading the source: used to pick inputs, never as expected results |
| `execution-logs/` | Write-ups of notable runs |
| `reports/` | Generated JUnit / HTML reports (git-ignored) |
