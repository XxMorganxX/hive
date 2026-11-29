"""Build (or pull) the images in hive/sandbox/images.py. Run through scripts/build-images.sh.

    python -m hive.sandbox.build [name ...]      # default: every image, in ALL_IMAGES order

A framework image is built from a staged context holding only its Dockerfile and the files
its ImageSpec names, so nothing else in the repo (experience/, suite data, hidden tests) is
ever sent to the Docker builder. The image is labelled with ImageSpec.source_sha256(), which
the backend checks before every run. A pinned base image is pulled by digest.

This talks to Docker and the package registries; nothing in the default test suite runs it.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from hive.sandbox.images import ALL_IMAGES, ImageSpec
from hive.sandbox.docker import DOCKER_BIN


def build_argv(spec: ImageSpec, context_dir: Path, docker_bin: str = DOCKER_BIN) -> list[str]:
    """The `docker build` command for one framework image, with every argument from its spec."""
    if spec.dockerfile is None:
        raise ValueError(f"image {spec.name!r} is a pinned base image; pull it instead")
    args = {**spec.build_args, "FRAMEWORK_VERSION": spec.framework_version or "",
            "HIVE_SOURCE_SHA256": spec.source_sha256()}  # fmt: skip
    argv = [docker_bin, "build", "--tag", spec.tag, "--file", str(context_dir / "Dockerfile")]
    for name in sorted(args):
        argv += ["--build-arg", f"{name}={args[name]}"]
    return [*argv, str(context_dir)]


def stage_context(spec: ImageSpec, destination: Path) -> Path:
    """Copy exactly the spec's Dockerfile and context files into `destination`."""
    assert spec.dockerfile is not None
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(spec.dockerfile, destination / "Dockerfile")
    for name, source in spec.context_files.items():
        shutil.copyfile(source, destination / name)
    return destination


def build(spec: ImageSpec, docker_bin: str = DOCKER_BIN) -> None:
    if not spec.built:
        print(f"==> pulling {spec.name}: {spec.tag}", flush=True)
        subprocess.run([docker_bin, "pull", spec.tag], check=True)
        return
    with tempfile.TemporaryDirectory(prefix=f"hive-image-{spec.name}-") as staging:
        context = stage_context(spec, Path(staging))
        print(f"==> building {spec.name}: {spec.tag}", flush=True)
        subprocess.run(build_argv(spec, context, docker_bin), check=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="build-images", description="Build HIVE's pinned container images.")
    parser.add_argument("names", nargs="*", help=f"images to build, of {', '.join(ALL_IMAGES)} (default: all)")
    args = parser.parse_args(argv)
    unknown = [name for name in args.names if name not in ALL_IMAGES]
    if unknown:
        parser.error(f"unknown image(s) {', '.join(unknown)}; known: {', '.join(ALL_IMAGES)}")
    names = args.names or list(ALL_IMAGES)
    try:
        for name in names:
            build(ALL_IMAGES[name])
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"build-images: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
