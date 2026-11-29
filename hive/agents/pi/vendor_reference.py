"""Vendor Pi's pinned extension API and docs into hive/agents/pi/reference/ (the overseer's
`context/reference/`, via ExtensionSpec.reference_dir).

Vendored, not read from the install: the copy is reproducible (P13), reviewed like code (P11)
and readable from the overseer's sandbox. What goes in:

- `types/<package>/...`: extensions/types.d.ts and every declaration file it imports, followed
  through relative imports and into the `types.d.ts` of pi-agent-core and pi-ai, keeping each
  package's own layout so relative imports still resolve. Generated model catalogs are left
  out (pi-ai's models.generated.d.ts alone is 0.5 MB of model ids, not API). pi-coding-agent's
  index.d.ts is added as-is: it lists everything an extension can import.
- `docs/`: extensions.md, settings.md, compaction.md, skills.md, prompt-templates.md.
- `examples/extensions/`: Pi's own example extensions, minus build output and lockfiles.

tests/test_pi_reference.py checks the copy against the installed Pi whenever one is present.
Re-run after a deliberate Pi upgrade: `uv run python -m hive.agents.pi.vendor_reference`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

REFERENCE_DIR = Path(__file__).with_name("reference")
NOTICE_FILE = "NOTICE.md"

CODING_AGENT = "@earendil-works/pi-coding-agent"
# Packages whose declarations the extension API imports, and where each one's root lives,
# relative to pi-coding-agent's root.
PACKAGES = {
    CODING_AGENT: Path("."),
    "@earendil-works/pi-agent-core": Path("node_modules/@earendil-works/pi-agent-core"),
    "@earendil-works/pi-ai": Path("node_modules/@earendil-works/pi-ai"),
}
API_ROOT = Path("dist/core/extensions/types.d.ts")
PACKAGE_INDEX = Path("dist/index.d.ts")
DOCS = ("extensions.md", "settings.md", "compaction.md", "skills.md", "prompt-templates.md")
EXAMPLES = Path("examples/extensions")
SKIPPED_EXAMPLE_PARTS = {"build", "node_modules"}
SKIPPED_EXAMPLE_NAMES = {"package-lock.json"}
SKIPPED_EXAMPLE_SUFFIXES = {".wasm"}

IMPORT_SOURCE = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*["']([^"']+)["']""")


def installed_pi_root(pi_bin: str = "pi") -> Path | None:
    """pi-coding-agent's package root, found from the `pi` on PATH (bin -> dist/cli.js), or None."""
    found = shutil.which(pi_bin)
    if found is None:
        return None
    root = Path(found).resolve().parent.parent
    return root if (root / "package.json").is_file() and (root / API_ROOT).is_file() else None


def installed_version(pi_root: Path) -> str:
    return json.loads((pi_root / "package.json").read_text(encoding="utf-8"))["version"]


def reference_sources(pi_root: Path) -> dict[str, Path]:
    """Every vendored file, as {path inside reference/: source path in the installed Pi}."""
    sources: dict[str, Path] = {}
    for path in _declaration_closure(pi_root):
        package, inside = _package_of(pi_root, path)
        sources[f"types/{package.split('/')[-1]}/{inside.as_posix()}"] = path
    sources[f"types/pi-coding-agent/{PACKAGE_INDEX.as_posix()}"] = pi_root / PACKAGE_INDEX
    for name in DOCS:
        sources[f"docs/{name}"] = pi_root / "docs" / name
    examples = pi_root / EXAMPLES
    for path in sorted(examples.rglob("*")):
        relative = path.relative_to(examples)
        if not path.is_file() or _skipped_example(relative):
            continue
        sources[f"examples/extensions/{relative.as_posix()}"] = path
    return dict(sorted(sources.items()))


def _skipped_example(relative: Path) -> bool:
    return (
        bool(SKIPPED_EXAMPLE_PARTS & set(relative.parts))
        or relative.name in SKIPPED_EXAMPLE_NAMES
        or relative.suffix in SKIPPED_EXAMPLE_SUFFIXES
        or any(part.startswith(".") for part in relative.parts)
    )


def _declaration_closure(pi_root: Path) -> list[Path]:
    seen: set[Path] = set()
    pending = [pi_root / API_ROOT]
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        for source in IMPORT_SOURCE.findall(path.read_text(encoding="utf-8")):
            target = _resolve_import(pi_root, path, source)
            if target is not None and target not in seen and not target.name.endswith(".generated.d.ts"):
                pending.append(target)
    return sorted(seen)


def _resolve_import(pi_root: Path, importer: Path, source: str) -> Path | None:
    """The declaration file an import names, or None when it is outside the vendored packages."""
    if source.startswith("."):
        base = Path(os.path.normpath(importer.parent / source))
        for candidate in (base.with_suffix(".d.ts") if base.suffix == ".js" else None, base / "index.d.ts"):
            if candidate is not None and candidate.is_file():
                return candidate
        return None
    package_root = PACKAGES.get(source)
    if package_root is None or source == CODING_AGENT:
        return None  # typebox, pi-tui, node built-ins; pi-coding-agent's own index is added as-is
    types = pi_root / package_root / "dist" / "types.d.ts"
    return types if types.is_file() else None


def _package_of(pi_root: Path, path: Path) -> tuple[str, Path]:
    # Longest root first: the dependencies live under pi-coding-agent's own root.
    for package, root in sorted(PACKAGES.items(), key=lambda item: -len(item[1].parts)):
        try:
            return package, path.relative_to(pi_root / root)
        except ValueError:
            continue
    raise ValueError(f"{path} is outside the vendored packages")


def notice(pi_root: Path) -> str:
    package = json.loads((pi_root / "package.json").read_text(encoding="utf-8"))
    return NOTICE_TEMPLATE.format(
        version=package["version"],
        source=pi_root,
        license=package.get("license", "unknown"),
        author=package.get("author", "the Pi authors"),
    )


def vendor(pi_root: Path, destination: Path = REFERENCE_DIR) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    for relative, source in reference_sources(pi_root).items():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (destination / NOTICE_FILE).write_text(notice(pi_root), encoding="utf-8")


NOTICE_TEMPLATE = """# Pi reference (vendored, read-only)

Pi {version}'s extension API and docs, copied verbatim from the installed package
`@earendil-works/pi-coding-agent` at `{source}` (plus its dependencies
`@earendil-works/pi-agent-core` and `@earendil-works/pi-ai`) by
`hive/agents/pi/vendor_reference.py`. HIVE pins Pi at this version; write extensions
against these files.

- `types/`: `pi-coding-agent/dist/core/extensions/types.d.ts` (`ExtensionAPI`, every event,
  `ExtensionContext`, `ToolDefinition`) and every declaration file it imports, in each
  package's own layout. `types/pi-coding-agent/dist/index.d.ts` lists what an extension can
  import from `@earendil-works/pi-coding-agent`.
- `docs/`: Pi's own guides to extensions, settings, compaction, skills and prompt templates.
  They describe interactive Pi too; HIVE's extension guide says what holds in a headless run.
- `examples/extensions/`: Pi's example extensions. Many use the TUI (`ctx.ui`), which is a
  no-op in HIVE's runs; `package.json` dependencies can't be installed in a HIVE candidate.

## License

The packages declare `"license": "{license}"` in their package.json and ship no license file.
The MIT License text, with the author named in package.json:

MIT License

Copyright (c) {author}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def main() -> int:
    pi_root = installed_pi_root()
    if pi_root is None:
        print("no installed pi found on PATH", file=sys.stderr)
        return 1
    vendor(pi_root)
    print(f"vendored Pi {installed_version(pi_root)} from {pi_root} into {REFERENCE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
