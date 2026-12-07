#!/usr/bin/env bash
# Build HIVE's pinned trial images (Pi, Deep Agents, Strands) and pull the pinned Python base
# that runs the egress sidecar and the hidden-case verifier (python_functions, bug_fix). Needs Docker and network
# access to the package registries; nothing else in HIVE needs either.
#
# Tags, base-image digests and build inputs all come from hive/sandbox/images.py. Re-run this
# after changing a Dockerfile, docker/pi/package-lock.json or a framework's requirements.txt:
# trials refuse an image whose recorded input hash no longer matches the repo.
#
# Usage: scripts/build-images.sh [python] [pi] [deepagents] [strands]   (default: all)
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"
exec uv run python -m hive.sandbox.build "$@"
