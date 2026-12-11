# CI proposal: no model downloads in PR builds

**Status:** proposal (2026-12-11). Nothing here is active; the workflows sit outside `.github/workflows`.

## Idea

Download models **once on `main`**, store them in the GitHub Actions cache, and have every PR job **restore** them instead of downloading. PR jobs can read caches created on their base branch, and LibreTranslate already skips the download when two or more model packages are installed (`libretranslate/init.py:20`). That means no code change is needed.

| File | Role |
|---|---|
| [warm-model-cache.yml](warm-model-cache.yml) | Runs on `main` (when dependencies or install code change), weekly, and on demand. Downloads the test models (`en,es`) and saves `~/.local/share/argos-translate` + `~/.cache/minisbd` to the cache |
| [run-tests.yml](run-tests.yml) | Replacement for `.github/workflows/run-tests.yml`. Restores models read-only in the Python matrix and the container healthcheck; caches pip, pre-commit and Docker layers |

## What changes per job

**`tests_python`** (7 Python versions)
- Restores the models before pytest, so `boot()` finds them and skips the download.
- Caches pip and the pre-commit hook environments.
- On a cache miss it prints a warning and falls back to downloading, so a cold cache slows the build but never breaks it.

**`test_docker_build`**
- Builds with buildx and the GitHub Actions layer cache.
- Saves the image as an artifact for the healthcheck job, instead of building a second time.
- Model-baked images (`with_models=true`) move to the nightly or release pipeline.

**`test_docker_healthcheck`**
- Runs the built image with the cached models mounted read-only and `LT_LOAD_ONLY=en,es`.
- Waits for a real `/translate` response instead of the Docker health status.

## Evidence

**Read-only mount, tested locally on 2026-12-11.** A container started with `--network none` and the models mounted read-only at `/home/libretranslate/.local/share/argos-translate`. It booted and translated `Hello world. How are you?` → `Bonjour. Comment ça va ?` in about 2 s, MiniSBD sentence splitting included. Nothing was downloaded.

**Upstream timings (LibreTranslate/LibreTranslate, PR run 45330881080, 2026-11-24).** Each job took 50–70 s; the full pytest step, en/es model download included, took **13 s**. The 5-minute delay therefore doesn't come from upstream's current jobs. It appears when a pipeline really installs models: more languages, slower runners or network, or the two jobs below once they're fixed. **Measure your own pipeline's step timings before and after adopting this.**

**Two existing jobs that don't test what they claim:**
1. **"Docker build with some models"** passes `--build-arg models=en,es` without `with_models=true`. The Dockerfile only installs models when `with_models=true`, so no models are ever installed (the step took 4 s).
2. **The Docker healthcheck** goes green within seconds, because `scripts/healthcheck.py` exits 0 while `/tmp/booting.flag` exists. It never checks that the service can translate.

## Rollout

1. Add `warm-model-cache.yml` to `main` and run it once (workflow_dispatch).
2. Replace `run-tests.yml`. On the first PR, check the "Check models were restored" step shows 2 or more packages and that no step logs `Updating language models`.
3. Compare step timings with the previous runs.
4. Optional: once trusted, turn the cache-miss warning into a failure so a broken cache gets noticed.

## Limits and follow-ups

- **Cache scope.** PRs from forks can read the base branch's cache but can't save to it, which is the intended behaviour here. Caches unused for 7 days are evicted, and the weekly run prevents that.
- **Model versions.** The cache holds whatever the Argos index served when it was warmed. The weekly refresh picks up new versions; tests aren't pinned to exact model versions.
- **Model-baked images** (nightly or release): in `docker/Dockerfile`, model installation runs *after* `COPY . .`, so any code change invalidates that layer. Moving it into a separate stage that depends only on the install script and dependency versions would let the buildx cache reuse it. That is a Dockerfile change, so it's out of scope for this proposal.
- **After the testability refactor**, most jobs use a fake translation engine and need no models at all. Only one contract or integration job would restore this cache.
- **Language list.** `LT_TEST_LANGS` must match the languages the tests load (`conftest.py`, `test_init.py`).
