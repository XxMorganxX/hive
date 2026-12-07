# Production image

The image runs on Linux, so every environment marker is evaluated with `sys_platform == "linux"`:
a dependency whose marker is false on Linux is not installed, and neither is anything that only
it pulls in.

`pip install ".[<extras>]"` installs the project's `dependencies` plus the optional dependency
groups named in `deploy/image.toml`. Dependency groups under `[dependency-groups]` (such as `dev`)
are never installed in the image.

Dependencies are transitive: everything a package depends on in `uv.lock` (subject to its
marker) is installed too. A package reached through several paths is installed once. The lock
file is shared with developer machines and CI, so it also lists packages the image never
installs.
