# A Python agent framework (Deep Agents or Strands) for HIVE trial containers. Built by
# scripts/build-images.sh, which stages the framework's own requirements.txt (the same lock
# scripts/setup-framework-venvs.sh installs on the host) and passes every ARG from
# hive/sandbox/images.py. The runner script is not baked in: the adapter mounts it read-only,
# so the image changes only when the lock or this file does.
#
# Pins (P13): the Python base by digest and every package by requirements.txt. The apt
# packages are what an agent's shell expects (git, curl); their versions are bounded by the
# base image's Debian release.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /opt/requirements.txt
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check -r /opt/requirements.txt

ARG FRAMEWORK
ARG FRAMEWORK_VERSION
ARG HIVE_SOURCE_SHA256
LABEL hive.image="${FRAMEWORK}" hive.framework.version="${FRAMEWORK_VERSION}" hive.source.sha256="${HIVE_SOURCE_SHA256}"
