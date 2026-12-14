# LibreTranslate with the en <-> fr models installed at build time.
#
# The services run on an internal Docker network with no route out, so they cannot
# download models when they start. Build this image (with internet access) first:
#
#   docker build -f environment/image/en-fr.Dockerfile -t libretranslate:en-fr environment/image
#
# BASE picks the published image to start from. The default is pinned to a release by
# digest (the same one CI uses, .github/workflows/blackbox.yml), so a rebuild gives the
# same server. 1.11.0 is the first release whose gunicorn workers don't hang on restart
# (upstream issue #1042).
ARG BASE=libretranslate/libretranslate:v1.11.0@sha256:0fc2e45e252c94adb64046e8f21a6635f860bdeceeff1a15283434a7b7f98c30
FROM ${BASE}

RUN ./venv/bin/python scripts/install_models.py --load_only_lang_codes en,fr
