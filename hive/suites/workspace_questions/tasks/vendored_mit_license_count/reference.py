"""Reference answer for vendored_mit_license_count: run with the task's files/ tree as the working directory.

Only libraries listed in third_party/vendor.toml ship; each one's license file in its own
directory decides its license.
"""

import tomllib
from pathlib import Path

LICENSE_NAMES = ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING")

manifest = tomllib.loads(Path("third_party/vendor.toml").read_text(encoding="utf-8"))
count = 0
for library in manifest["library"]:
    directory = Path(library["path"])
    (license_file,) = [directory / name for name in LICENSE_NAMES if (directory / name).exists()]
    if license_file.read_text(encoding="utf-8").splitlines()[0].strip() == "MIT License":
        count += 1
print(count)
