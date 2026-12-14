# Early-stage validation and architecture brief

Work done before the black-box suite existed, on 2026-12-11, against local containers
built from LibreTranslate `main@343d953`.

| Path | What |
|---|---|
| [ARCHITECTURE_BRIEF.md](ARCHITECTURE_BRIEF.md) | Architecture brief for running LibreTranslate as an internal multi-tenant gateway on Kubernetes. Section 10 lists every test run so far and its results |
| [API_VALIDATION.md](API_VALIDATION.md) | Live curl validation: findings F1–F18 and the status-code matrix |
| [scripts/](scripts/) | The curl suites A–D (bash). They start their own containers from `libretranslate-local:test` on ports 5001–5004 |
| [results/](results/) | Their raw output. Test API keys are redacted; the containers they belonged to no longer exist |
| [ci/](ci/) | Proposal: cache the models in CI so PR builds skip the download (GitHub Actions; not run yet) |

Unlike `blackbox-tests/`, these suites are white-box: they start LibreTranslate with chosen
settings and use `ltmanage` inside the container.
