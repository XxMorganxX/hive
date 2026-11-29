# Pi for HIVE trial containers. Built by scripts/build-images.sh, which passes every ARG from
# hive/sandbox/images.py (the single source of truth) and labels the image with a hash of its
# inputs. Never pushed or pulled: it is built locally from this directory.
#
# Pins (P13): the Node base by digest, and every npm package by package-lock.json, generated
# in that base with `npm install --package-lock-only`. Pi's own dependencies use caret ranges,
# so a plain `npm install -g` could drift. The apt packages are what a coding agent's shell
# expects on the host (git, curl, python3) plus the fd and ripgrep binaries Pi's find/grep tools
# use; their versions are bounded by the base image's Debian release, not pinned one by one.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl fd-find git python3 ripgrep \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/pi
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
ENV PATH=/opt/pi/node_modules/.bin:$PATH
WORKDIR /

ARG FRAMEWORK_VERSION
ARG HIVE_SOURCE_SHA256
LABEL hive.image="pi" hive.framework.version="${FRAMEWORK_VERSION}" hive.source.sha256="${HIVE_SOURCE_SHA256}"
