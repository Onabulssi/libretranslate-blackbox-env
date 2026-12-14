# LibreTranslate black-box testing

Everything for testing LibreTranslate as an internal, multi-tenant translation gateway:
the test environment, the black-box test suite, the earlier validation work with the
architecture brief, and the chat history these were built in.

## What's where

Read the folders in this order:

| # | Folder | What it is | Start with |
|---|---|---|---|
| 1 | [`environment/`](environment/) | The **system under test**: LibreTranslate behind an HTTPS proxy, in Docker Compose. Produces the handoff (CA certificate and API keys) for the tester | [README](environment/README.md) |
| 2 | [`blackbox-tests/`](blackbox-tests/) | The **black-box test suite**. Talks to the service over HTTPS only, using the published description and the handoff | [README](blackbox-tests/README.md), then [PLAN](blackbox-tests/PLAN.md) |
| 3 | [`early-validation/`](early-validation/) | Earlier **white-box validation** (curl suites A–D) and the **architecture brief** for running LibreTranslate on Kubernetes | [ARCHITECTURE_BRIEF](early-validation/ARCHITECTURE_BRIEF.md) |
| 4 | [`chat-history/`](chat-history/) | Markdown exports of the Claude Code sessions the work above came from | [README](chat-history/README.md) |

CI: [`.github/workflows/blackbox.yml`](.github/workflows/blackbox.yml) starts the
environment, runs the suite and uploads the JUnit report on every push to `main` and on
pull requests. It builds from LibreTranslate `v1.11.0`, pinned by digest, and serves each
instance with gunicorn and 4 workers, as the published image does in production.
[`.github/workflows/random-order.yml`](.github/workflows/random-order.yml), started by hand,
runs the suite n times in random order and saves one report for all the runs.
[`.github/workflows/nightly-ratelimit.yml`](.github/workflows/nightly-ratelimit.yml)
runs the opt-in rate-limit tests (`-m ratelimit`) the same way every night.

## Quick start

Build the LibreTranslate image with the en/fr models (once), from the repository root:

```powershell
docker build -f environment/image/en-fr.Dockerfile -t libretranslate:en-fr environment/image
```

Start the environment and create the handoff, from `environment/` (to run gunicorn as CI
does, see [environment/README.md](environment/README.md#how-its-built)):

```powershell
docker compose up -d
```
```powershell
python wait_healthy.py
```
```powershell
python seed_keys.py
```

Run the suite, from `blackbox-tests/`:

```powershell
.\runner\run.ps1 -Handoff ..\environment\handoff
```

`environment/handoff/` contains API keys. It's git-ignored: don't commit or share it.
