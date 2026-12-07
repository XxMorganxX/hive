# Vendored libraries

We vendor a handful of small pure-Python libraries so the CLI installs with no dependencies.
`vendor.toml` lists the libraries that currently ship. When a library is dropped we remove it
from `vendor.toml` first; its directory under `third_party/` is deleted in a later cleanup, so
some directories here are leftovers that no longer ship.

Each library's own license file (LICENSE, LICENSE.txt, LICENSE.md or COPYING) in its directory
is the authority on how it is licensed.
