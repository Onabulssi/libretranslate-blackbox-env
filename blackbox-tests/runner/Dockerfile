# Test runner image: the suite and its dependencies, nothing about the server.
# Build context is the suite folder (blackbox-tests/):  docker build -f runner/Dockerfile .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /suite
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY pytest.ini ./
COPY lt_client ./lt_client
COPY schemas ./schemas
COPY targets ./targets
COPY tests ./tests

RUN useradd --create-home --uid 10001 runner \
 && mkdir -p /suite/reports \
 && chown -R runner /suite
USER runner

# The handoff (CA + keys) is mounted read-only at /handoff by run.ps1 / run.sh.
ENV LT_TARGET=local-docker \
    LT_ENV_FILE=/handoff/handoff.env

ENTRYPOINT ["python", "-m", "pytest"]
