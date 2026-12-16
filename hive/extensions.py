"""The framework-neutral half of extensions (docs/FOUNDING_PRINCIPLES.md §5.2).

Extension code stays native to each framework; this module holds what is shared and
trusted: which candidate files are extensions, the rule that decides whether a run's
extensions all loaded, and the one rendering of an adapter's ExtensionSpec that every
overseer reads. The controller applies `load_problem` itself, so an adapter that quietly
skips a broken extension can't make a candidate look like it ran as written (P8).
"""

from __future__ import annotations

from collections.abc import Sequence

from hive.candidate import Candidate, content_files
from hive.contracts import EXTENSIONS_DIR, LIFECYCLE_POINTS, ExtensionSpec, LoadReport

# Load-report entries for code HIVE itself adds to a run (e.g. "hive:team", Pi's team runtime)
# are named with this prefix. No candidate file is named so, and no expected list names them.
HIVE_EXTENSION_PREFIX = "hive:"


def expected_extension_files(candidate: Candidate, spec: ExtensionSpec | None) -> list[str]:
    """Candidate-relative paths of every extension that must load, sorted.

    A file directly in `extensions/` with a declared suffix is one extension. A directory
    `extensions/<name>/` holding one of the spec's `package_entries` is one extension, named by
    the directory; everything else inside it is a helper. Anything else is not expected to load:
    the adapter's validate decides whether it is allowed at all.
    """
    if spec is None:
        return []
    expected = set()
    for relative in content_files(candidate.root):
        parts = relative.parts
        if parts[0] != EXTENSIONS_DIR:
            continue
        if len(parts) == 2 and relative.suffix in spec.suffixes:
            expected.add(relative.as_posix())
        elif len(parts) == 3 and parts[2] in spec.package_entries:
            expected.add(f"{EXTENSIONS_DIR}/{parts[1]}")
    return sorted(expected)


def load_problem(
    expected: Sequence[str], report: LoadReport | None, *, run_errored: bool = False
) -> tuple[str, str] | None:
    """(error_class, detail) when the run did not run the candidate's extensions as written.

    A completed run must account for every expected file: missing from the report, or marked
    not loaded, is a load failure. A run that errored may have stopped before it loaded
    anything (a runner crash, a framework that never started, a timeout), so its report is
    evidence against the candidate only where it affirmatively says a file failed: marked not
    loaded with a reason. Without one, a missing report or entry is explained by the run's
    own error. Runtime errors count either way: the code ran and threw.

    An entry for HIVE's own code (HIVE_EXTENSION_PREFIX) is held to the same rule though nothing
    expects it: the run needed it, so one marked not loaded means the run did not run as built.
    """
    if expected and report is None and not run_errored:
        return "harness_load_error", f"the adapter returned no load report for {len(expected)} extension file(s)"
    if report is None:
        return None
    by_path = {load.path: load for load in report.extensions}
    failures = []
    affirmative = False
    for path in expected:
        load = by_path.get(path)
        if load is None:
            failures.append(f"{path}: not loaded (absent from the load report)")
        elif not load.loaded:
            failures.append(f"{path}: failed to load: {load.error or 'no reason given'}")
            affirmative = affirmative or load.error is not None
    for load in report.extensions:
        if load.path.startswith(HIVE_EXTENSION_PREFIX) and load.path not in expected and not load.loaded:
            failures.append(f"{load.path}: failed to load: {load.error or 'no reason given'}")
            affirmative = affirmative or load.error is not None
    if failures and (affirmative or not run_errored):
        return "harness_load_error", "; ".join(failures)
    if report.runtime_errors:
        return "extension_error", "extension code threw during the run: " + "; ".join(report.runtime_errors)
    return None


def render_extension_guide(spec: ExtensionSpec | None) -> str:
    """Markdown for the overseer: how to write an extension for this framework, and where it can hook."""
    if spec is None:
        return ""
    suffixes = ", ".join(f"`{suffix}`" for suffix in spec.suffixes)
    lines = [
        "# Extensions",
        "",
        f"Extensions are {spec.language} files in the candidate's `{EXTENSIONS_DIR}/` directory "
        f"(file types: {suffixes}). Each one hooks the agent loop.",
        "",
        f"- **Each file must:** {spec.entry_convention}",
        f"- **Framework version:** {spec.framework_version} (pinned; write against this version's API)",
    ]
    if spec.package_entries:
        entries = " or ".join(f"`{EXTENSIONS_DIR}/<name>/{entry}`" for entry in spec.package_entries)
        lines.append(
            f"- **Packages:** a directory with {entries} is one extension, and its entry file follows the "
            "rule above. Other files in the directory are helper modules or data files it can import or read."
        )
    if spec.reference_dir is not None:
        lines.append(
            "- **Full API:** the framework's own source and docs at the pinned version are in "
            "`context/reference/` (read-only). The excerpt below is a starting point; read the reference "
            "for anything it leaves out."
        )
    lines += [
        "- **Checked by the controller:** every extension file must load. One that fails to load makes the "
        "trial `harness_load_error`; extension code that throws during the run makes it `extension_error`. "
        "Both score 0.",
        "",
        "## Where an extension can hook in",
        "",
        "| Point | Support | Native API | Can modify | Caveats |",
        "|---|---|---|---|---|",
    ]
    declared = {point.id: point for point in spec.lifecycle}
    for point_id in LIFECYCLE_POINTS:
        point = declared.get(point_id)
        if point is None:
            lines.append(f"| `{point_id}` | not declared | | | |")
        else:
            lines.append(
                f"| `{point_id}` | {point.support} | {_cell(point.native_api)} | {_cell(point.can_modify)} "
                f"| {_cell(point.caveats)} |"
            )
    if spec.forbidden:
        lines += ["", "## Never use", ""]
        # Plain bullets: an entry is Markdown and carries its own code spans.
        lines += [f"- {entry}" for entry in spec.forbidden]
    if spec.api_reference:
        lines += ["", f"## API reference (pinned, {spec.framework_version})", "", spec.api_reference.rstrip()]
    return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    # Keep a table cell on one row.
    return text.replace("|", "\\|").replace("\n", " ")
