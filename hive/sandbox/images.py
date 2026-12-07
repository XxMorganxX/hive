"""Every container image HIVE runs: the single source of truth for tags, pins and build inputs (P13).

Two kinds:

- **Base images**, pulled and pinned by digest: the Python image that runs the egress sidecar
  (hive/sandbox/egress.py) and stdlib verifiers such as the hidden-case runner (hive/suites/hidden_cases/).
- **Framework images**, built locally by scripts/build-images.sh from a Dockerfile in docker/
  and a small set of input files: Pi from docker/pi/ (its package-lock.json pins every npm
  package), Deep Agents and Strands from docker/python-framework/ with the same
  requirements.txt their host venvs use (scripts/setup-framework-venvs.sh).

A framework image is labelled with a hash of everything that went into it (`source_sha256`:
the Dockerfile, the input files, the build arguments). Before a trial runs, the backend
recomputes that hash from the repo and refuses an image whose label differs, so an image
built from an older lock or Dockerfile can't run under a newer pin. The adapter then runs its
own version check inside the image, the same check it makes on the host.

Which image a framework uses is named here, and each adapter picks its own entry: the
backend itself never knows which framework it is running (P5).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_DIR = REPO_ROOT / "docker"

# Labels every framework image carries. Read back by DockerBackend.check_image.
LABEL_IMAGE = "hive.image"
LABEL_FRAMEWORK_VERSION = "hive.framework.version"
LABEL_SOURCE_SHA256 = "hive.source.sha256"

# Pinned by digest (a multi-arch index digest, so the same pin works on arm64 and amd64).
PYTHON_BASE = "python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1"
NODE_BASE = "node:24-slim@sha256:a5f4366e834695d5f363b920c104953a535d3a9864d1bdf74566a0ebe01daee5"


@dataclass(frozen=True)
class ImageSpec:
    """One image. `dockerfile` None means a pinned base image that is pulled, never built."""

    name: str  # short name: "pi", "deepagents", "strands", "python"
    tag: str  # what `docker run` names
    framework_version: str | None = None  # the pin the image provides; None for a base image
    dockerfile: Path | None = None
    # Build-context file name -> source file. Only these files are sent to the builder.
    context_files: Mapping[str, Path] = field(default_factory=dict)
    build_args: Mapping[str, str] = field(default_factory=dict)
    # The framework's interpreter or CLI inside the image, for adapters that name it in argv.
    executable: str | None = None

    @property
    def built(self) -> bool:
        return self.dockerfile is not None

    def source_sha256(self) -> str:
        """A hash of every input of the build, recomputed from the repo for the staleness check."""
        if self.dockerfile is None:
            raise ValueError(f"image {self.name!r} is a pinned base image; it has no build inputs")
        digest = hashlib.sha256()

        def add(label: str, data: bytes) -> None:
            digest.update(f"{label}\0{len(data)}\0".encode())
            digest.update(data)

        add("Dockerfile", self.dockerfile.read_bytes())
        for name in sorted(self.context_files):
            add(f"file:{name}", self.context_files[name].read_bytes())
        for name in sorted(self.build_args):
            add(f"arg:{name}", self.build_args[name].encode())
        add("framework_version", (self.framework_version or "").encode())
        return digest.hexdigest()


PYTHON_IMAGE = ImageSpec(name="python", tag=PYTHON_BASE, executable="python")

PI_VERSION = "0.75.3"
PI_IMAGE = ImageSpec(
    name="pi",
    tag=f"hive-pi:{PI_VERSION}",
    framework_version=PI_VERSION,
    dockerfile=DOCKER_DIR / "pi" / "Dockerfile",
    context_files={
        "package.json": DOCKER_DIR / "pi" / "package.json",
        "package-lock.json": DOCKER_DIR / "pi" / "package-lock.json",
    },
    build_args={"BASE_IMAGE": NODE_BASE},
    executable="pi",
)

# The Python framework images share one Dockerfile; each installs its own lock into /opt/venv.
PYTHON_FRAMEWORK_DOCKERFILE = DOCKER_DIR / "python-framework" / "Dockerfile"
VENV_PYTHON = "/opt/venv/bin/python"


def _python_framework_image(framework: str, version: str) -> ImageSpec:
    return ImageSpec(
        name=framework,
        tag=f"hive-{framework}:{version}",
        framework_version=version,
        dockerfile=PYTHON_FRAMEWORK_DOCKERFILE,
        context_files={"requirements.txt": REPO_ROOT / "hive" / "agents" / framework / "requirements.txt"},
        build_args={"BASE_IMAGE": PYTHON_BASE, "FRAMEWORK": framework},
        executable=VENV_PYTHON,
    )


DEEPAGENTS_IMAGE = _python_framework_image("deepagents", "0.7.28")
STRANDS_IMAGE = _python_framework_image("strands", "1.61.1")

# Everything scripts/build-images.sh knows about, in build order.
ALL_IMAGES: Mapping[str, ImageSpec] = {
    image.name: image for image in (PYTHON_IMAGE, PI_IMAGE, DEEPAGENTS_IMAGE, STRANDS_IMAGE)
}
