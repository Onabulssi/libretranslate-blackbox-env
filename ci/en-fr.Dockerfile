# LibreTranslate with the en <-> fr models installed at build time.
#
# The services run on an internal Docker network with no route out, so they cannot
# download models when they start. Build this image (with internet access) first:
#
#   docker build -f ci/en-fr.Dockerfile -t libretranslate:en-fr ci
#
# BASE picks the published image to start from.
ARG BASE=libretranslate/libretranslate:latest
FROM ${BASE}

RUN ./venv/bin/python scripts/install_models.py --load_only_lang_codes en,fr
