"""Vendor strands-agents' pinned API source into hive/agents/strands/reference/ (the overseer's
`context/reference/`, via ExtensionSpec.reference_dir).

Vendored, not read from the install: the copy is reproducible (P13), reviewed like code (P11)
and readable from the overseer's sandbox. It is the API an extension programs against, copied
verbatim under `reference/strands/` in the package's own layout: the Agent, hooks and events,
plugins, interventions, tools and executors, conversation and context managers, background
tasks, multi-agent (Swarm, Graph, subagent specs), the vended tools HIVE offers or an extension
may build on, and the vended plugins. Left out: model providers (the model is locked, P3),
sessions, memory, telemetry, bidi and the event loop's internals.

tests/test_strands_surface.py checks the copy against the installed SDK whenever the venv is
present. Re-run after a deliberate upgrade: `uv run python -m hive.agents.strands.vendor_reference`.
This module imports only the standard library: it finds the SDK through the venv's interpreter.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REFERENCE_DIR = Path(__file__).with_name("reference")
SOURCE_DIR = "strands"  # reference/strands/ mirrors the installed strands/ package
README_FILE = "README.md"
NOTICE_FILE = "NOTICE"
DEFAULT_PYTHON = Path(__file__).resolve().parents[3] / ".venvs" / "strands" / "bin" / "python"

# Paths inside the installed `strands` package: single modules, then whole subpackages.
MODULES = (
    "__init__.py",
    "agent/__init__.py", "agent/agent.py", "agent/agent_result.py", "agent/state.py", "agent/_agent_as_tool.py",
    "agent/conversation_manager/__init__.py", "agent/conversation_manager/conversation_manager.py",
    "agent/conversation_manager/null_conversation_manager.py",
    "agent/conversation_manager/sliding_window_conversation_manager.py",
    "agent/conversation_manager/summarizing_conversation_manager.py",
    "_context_manager/__init__.py", "_context_manager/context_manager.py", "_context_manager/presets.py",
    "_context_manager/types.py", "experimental/context_manager/__init__.py",
    "background_tasks/__init__.py", "background_tasks/_types.py",
    "hooks/__init__.py", "hooks/events.py", "hooks/registry.py",
    "plugins/__init__.py", "plugins/plugin.py", "plugins/decorator.py", "plugins/registry.py",
    "plugins/multiagent_plugin.py",
    "interventions/__init__.py", "interventions/actions.py", "interventions/handler.py",
    "tools/__init__.py", "tools/decorator.py", "tools/tool_provider.py",
    "tools/executors/__init__.py", "tools/executors/concurrent.py", "tools/executors/sequential.py",
    "types/agent.py", "types/content.py", "types/event_loop.py", "types/exceptions.py", "types/tools.py",
    "multiagent/__init__.py", "multiagent/base.py", "multiagent/graph.py", "multiagent/spec.py",
    "multiagent/swarm.py",
    "vended_tools/__init__.py",
)  # fmt: skip
SUBPACKAGES = (
    "_context_manager/strategies", "vended_tools/shell", "vended_tools/file_editor", "vended_tools/python_repl",
    "vended_tools/notebook", "vended_tools/subagent", "vended_plugins", "vended_interventions/cedar",
)  # fmt: skip

LOCATE = ("import importlib.metadata as m, pathlib, strands; "
          "dist = m.distribution('strands-agents'); "
          "print(strands.__path__[0]); print(dist.version); "
          "print(pathlib.Path(dist.locate_file(next(f for f in dist.files if f.name == 'LICENSE'))))")  # fmt: skip


def installed_strands(python: Path = DEFAULT_PYTHON) -> tuple[Path, str, Path]:
    """(the installed strands package dir, its version, its LICENSE file), via the venv's interpreter."""
    completed = subprocess.run([str(python), "-I", "-c", LOCATE], capture_output=True, text=True, check=True, timeout=60)
    package, version, license_file = completed.stdout.strip().splitlines()[-3:]
    return Path(package), version, Path(license_file)


def reference_sources(package_dir: Path) -> dict[str, Path]:
    """Every vendored file, as {path inside reference/strands/: source path in the installed package}."""
    sources = {relative: package_dir / relative for relative in MODULES}
    for subpackage in SUBPACKAGES:
        for path in sorted((package_dir / subpackage).rglob("*.py")):
            sources[path.relative_to(package_dir).as_posix()] = path
    return dict(sorted(sources.items()))


def vendor(package_dir: Path, version: str, license_file: Path, destination: Path = REFERENCE_DIR) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    sources = reference_sources(package_dir)
    for relative, source in sources.items():
        target = destination / SOURCE_DIR / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    listing = "\n".join(f"- `strands/{relative}`" for relative in sources)
    (destination / README_FILE).write_text(README_TEMPLATE.format(version=version, listing=listing), encoding="utf-8")
    notice = license_file.with_name("NOTICE")
    header = notice.read_text(encoding="utf-8").strip() if notice.is_file() else ""
    (destination / NOTICE_FILE).write_text(
        NOTICE_TEMPLATE.format(version=version, notice=header, license=license_file.read_text(encoding="utf-8")),
        encoding="utf-8",
    )


README_TEMPLATE = """# strands-agents reference (vendored, read-only)

strands-agents {version}'s own Python source for the API an extension uses, copied verbatim from
the installed package (`.venvs/strands/lib/python3.12/site-packages/strands/`) by
`hive/agents/strands/vendor_reference.py`. HIVE pins Strands at this version; write extensions
against these files. Licensed Apache-2.0 (see NOTICE).

Start with `strands/agent/agent.py` (`Agent.__init__` and `as_tool`), `strands/hooks/events.py`
(every event and the fields a hook may write), `strands/plugins/plugin.py` and
`strands/interventions/handler.py`. HIVE's extension guide says what HIVE adds or locks: every
`Agent` gets the experiment's model, HIVE's retry and sandbox, and HIVE's trace hooks.

Files:

{listing}
"""

NOTICE_TEMPLATE = """This directory vendors source files of strands-agents {version}
(https://github.com/strands-agents/sdk-python), unmodified, under the Apache License 2.0.

{notice}

{license}"""


def main() -> int:
    package_dir, version, license_file = installed_strands()
    vendor(package_dir, version, license_file)
    print(f"vendored strands-agents {version} from {package_dir} into {REFERENCE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
