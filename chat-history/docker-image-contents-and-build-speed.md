# Docker image contents and build speed

- **Session:** `298a87f0-0221-4771-9a4c-082a6bf6d3a8`
- **Started:** 2026-12-11T09:03:57.019Z
- **Last activity:** 2026-12-11T09:34:57.886Z

> Exported from a Claude Code session. Tool calls are summarized in one line; tool outputs, internal reasoning and sub-agent transcripts are omitted.

---

## 🧑 User

what does the docker image contain ? can we make it build faster ?

---

## 🤖 Claude

- 🔧 **update_plan** — plan: Read Dockerfiles and build context; Summarize contents and speedups

- 🔧 **Bash** — List Docker files and print them

- 🔧 **Bash** — Read packaging, compose and CI config

- 🔧 **Bash** — Check dependency metadata and CI publish workflow

- 🔧 **Bash** — Check whether Docker is available locally

- 🔧 **wrap_up** — You now have a breakdown of what the image contains and why it builds slowly. Nothing has been changed yet. Docker 29.9 runs on this machine, so before/after build times can be measured.

The image can build much faster. Right now, any code change makes Docker reinstall every Python dependency from scratch, and the published arm64 image is built under emulation. I haven't changed anything yet.

## What the image contains

The main build file is [docker/Dockerfile](docker/Dockerfile). It builds in two stages:

**Build stage** (`python:3.11.14-slim-bookworm`)
- Installs `gcc`, `g++` and `pkg-config`, and upgrades the system packages.
- Creates a Python environment in `/app/venv`, compiles the interface translations, then installs `numpy<2`, `gunicorn` and the app itself.
- The main dependencies are the translation engine (`ctranslate2`, `sentencepiece`, `sacremoses`), sentence splitting (`minisbd` → `onnxruntime`), file translation (`PyMuPDF`, `lxml`, `beautifulsoup4`), and Flask with its add-ons. There is no PyTorch.

**Final stage** (same base image)
- Adds a user `libretranslate` (uid 1032) and copies all of `/app` over, including the Python environment.
- Language models are only downloaded if you pass `--build-arg with_models=true` (optionally with `models=en,es`). They go into `/home/libretranslate/.local`. Otherwise they download on first start.
- Starts through [scripts/entrypoint.sh](scripts/entrypoint.sh), which runs gunicorn on port 5000.

The other files in `docker/` (arm, cuda, sshd, api-key) are variations of the same layout.

## Why it's slow, and the fixes

1. **Code changes force a full reinstall.** `COPY . .` comes before `pip install .`, so editing any file reinstalls every dependency. The fix is to copy `pyproject.toml`, `VERSION` and `README.md` first and install only the dependencies. Then copy the source and install the app with `--no-deps`. After that, code edits take seconds.
2. **Nothing is cached between builds.** The build runs `pip cache purge` and uses `--no-cache-dir`. Adding `RUN --mount=type=cache,target=/root/.cache/pip` keeps downloaded packages between builds without adding to the image size. Switching from `pip` to `uv` would also make installs several times faster.
3. **Extra system work.** `apt-get upgrade` runs on every rebuild of that layer. `gcc`/`g++` look unnecessary, because all dependencies ship ready-built packages for amd64 and arm64. I'd remove both and check that the build still passes.
4. **Models re-download after every code change.** When `with_models=true`, the multi-GB model download runs after the app is copied. Moving it to right after the dependency install fixes this.
5. **The arm64 image is built under emulation in CI.** [publish-docker.yml](.github/workflows/publish-docker.yml) builds `linux/amd64,linux/arm64` on one x86 runner, so arm64 runs under QEMU. This is probably the biggest cost in CI. Building each platform on a native runner (`ubuntu-24.04-arm` for arm64) and merging the two afterwards would fix it. CI already caches layers, so fix 1 helps there too.

## Bugs I noticed along the way
- **[cuda.Dockerfile](docker/cuda.Dockerfile):** `pip install --no-cache-dir onnxruntime-gpu>=1.10.0` isn't quoted. The shell reads `>` as "write output to a file", so the version limit is ignored and a stray file named `=1.10.0` ends up in `/app`. The build also installs `onnxruntime` and then removes it again.
- **[run-tests.yml](.github/workflows/run-tests.yml):** the "Docker build with some models" step passes `models=en,es` without `with_models=true`, so it never downloads any models.

Docker is installed here, so I can measure the build time before and after the changes.

---

## 🧑 User

can we build it with fewer models ?

---

## 🤖 Claude

- 🔧 **Bash** — Read model install logic and related options

- 🔧 **wrap_up** — You can choose which languages go into the image by passing build arguments, with no Dockerfile changes. Nothing was changed or built this turn.

Yes, and you don't need to change the Dockerfile. By default the image contains **no** models; they download the first time the container starts. To build models in, pass two build arguments:

```powershell
docker build -f docker/Dockerfile --build-arg with_models=true --build-arg models=en,es,fr,de -t libretranslate .
```

- `with_models=true` is required. With only `models=...` set, nothing is downloaded. That's the mistake in the CI test I mentioned.
- `models=` takes a comma-separated list of language codes. Leaving it empty while `with_models=true` downloads every available model, which is several GB.

**English needs to be in the list.** The code keeps only models whose source *and* target language are both in your list ([libretranslate/init.py:39](libretranslate/init.py:39)). Most models go between English and another language, and LibreTranslate translates something like French→German through English. So `models=fr,de` alone would give you few or no models, while `models=en,fr,de` covers all three languages in every direction. A code with no model at all makes the build fail with "Unavailable language codes".

**Option without models in the image:** build it without models and limit what downloads when the container starts. The commented-out block in [docker-compose.yml](docker-compose.yml) shows how:

```yaml
environment:
  - LT_LOAD_ONLY=en,fr
  - LT_UPDATE_MODELS=true
volumes:
  - libretranslate_models:/home/libretranslate/.local:rw
```

The volume keeps the models between restarts, so they download only once. This keeps the image and the build small. Building them in makes sense when the server has no internet access or must work immediately after starting.

---

## 🧑 User

build it with en fr

---

## 🤖 Claude

- 🔧 **update_plan** — plan: Build image with en,fr models; Check image size and installed models

- 🔧 **Bash** — Build the Docker image with English and French models

The build is running in the background with `models=en,fr`, tagged `libretranslate:en-fr`. I'll report the build time, image size and installed models when it finishes.

---

## 🧑 User

run it and test a translation

---

## 🤖 Claude

- 🔧 **update_plan** — plan: Build image with en,fr models; Check image size and installed models; Run container on port 5000; Test en→fr and fr→en translation

The image is still building, so I can't start the container yet. When the build finishes I'll run it on port 5000, wait until its health check passes, and send an English→French and a French→English translation to `/translate`.

---

## 🧑 User

<task-notification>
<task-id>bqynpeilh</task-id>
<tool-use-id>toolu_01Bw8KTKYfnnEhcyybre3ko2</tool-use-id>
<output-file>~\AppData\Local\Temp\claude\422e6d1fb12badd5\298a87f0-0221-4771-9a4c-082a6bf6d3a8\tasks\bqynpeilh.output</output-file>
<status>completed</status>
<summary>Background command "Build the Docker image with English and French models" completed (exit code 0)</summary>
</task-notification>

---

## 🤖 Claude

- 🔧 **Bash** — Show build result, image size and models downloaded

- 🔧 **Bash** — Show build time and start the container

- 🔧 **Bash** — Wait for the server and send test translations

- 🔧 **Bash** — Check container status and logs

- 🔧 **Bash** — Check line endings of the entrypoint script

- 🔧 **Bash** — Start container bypassing the entrypoint script and wait

- 🔧 **Bash** — Send test translations to the running container

- 🔧 **Bash** — Retry French to English with escaped accent

- 🔧 **Bash** — Isolate the cause of the French request error

- 🔧 **Bash** — Send French request as a UTF-8 file

- 🔧 **wrap_up** — The en/fr image built in about 5 minutes (1.26 GB) and translates correctly both ways. Its normal startup script fails because this Windows checkout gave it CRLF line endings, so the container `lt-en-fr` is running on p…

Translation works in both directions. But the image's normal startup is broken when it's built from this Windows checkout, so I had to start the server a different way for the test.

**Build:** about 5 minutes. The image is 1.26 GB with just two models: English→French and French→English.

**Startup problem:** the container stopped right away with `exec ./scripts/entrypoint.sh: no such file or directory`. Git on Windows (`core.autocrlf=true`) checked `scripts/entrypoint.sh` out with Windows (CRLF) line endings, so Linux can't run it. [.gitattributes](.gitattributes) forces Linux (LF) endings only for `*.py` files, not `*.sh`. To test anyway, I started the server directly with `--entrypoint ./venv/bin/libretranslate --host 0.0.0.0`. That skips the script's gunicorn setup, so this is fine for a test but not how the image should run in production.

**Results** (served at `http://localhost:5000`):

| Request | Result |
|---|---|
| `/languages` | only `en` and `fr` |
| en → fr: "Hello, how are you today? The weather is nice." | "Bonjour, comment ça va aujourd'hui ? Le temps est beau." |
| fr → en: "Bonjour, je voudrais réserver une table pour deux personnes. Le café est très bon." | "Hello, I'd like to book a table for two people. Coffee is very good." |
| auto → fr: "Where is the train station?" | detected `en`, "Où est la gare ?" |
| de → en | `de is not supported`, as expected |

My first French test returned an error. That was my Windows shell sending the accented "é" in the wrong encoding, not a server problem: the same text sent as a UTF-8 file translated correctly.

The container `lt-en-fr` is still running on port 5000. To stop it:

```powershell
docker rm -f lt-en-fr
```

The fix for the startup problem is one line in `.gitattributes` (`*.sh text eol=lf`), then renormalizing the checkout so the script gets LF endings, then rebuilding.

---

## 🧑 User

Not now

---

## 🤖 Claude

OK, I'll leave the line endings as they are. Until that's fixed, an image built from this checkout will only start with the entrypoint bypassed, the way I ran it for the test.

The `lt-en-fr` container is still running on port 5000.
