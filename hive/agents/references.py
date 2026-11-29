"""A candidate's prompts must not name extensions or skills it doesn't ship (tasks/harness2-adoptions.md §3).

An overseer that writes "the guard in extensions/guard.ts blocks rm" into a prompt without
adding the file has made a candidate that tells the model about a guard that never loads. The
adapters reject that in `validate()`, before anything is paid for, through this one shared check.
It follows Harness²'s discard rule that every script or extension a harness names must ship.

What counts as a reference: in any Markdown file of the candidate, a path that starts with one of
the adapter's directories (`extensions/...`, `skills/...`), optionally written as a virtual
absolute path (`/skills/...`, as Deep Agents shows them), and is not part of a longer path or a
URL. Placeholders (`extensions/<name>.ts`), globs (`extensions/*.ts`) and the bare directory
(`extensions/`) are not references. The reference is satisfied when the path exists in the
candidate, or when it names a shipped file without its suffix (`extensions/guard` for
`extensions/guard.py`). Only Markdown is read: code mentions import paths that mean other things.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from hive.candidate import content_files

MARKDOWN_SUFFIX = ".md"


def missing_reference_problems(root: Path, directories: Sequence[str]) -> list[str]:
    """One problem per (file, path) where a Markdown file names a path under `directories` that doesn't ship."""
    if not directories:
        return []
    alternatives = "|".join(re.escape(directory) for directory in directories)
    pattern = re.compile(rf"(?<![\w./:-])/?(?P<path>(?:{alternatives})/[\w.\-/]*[\w-])")
    files = content_files(root)
    shipped = {relative.as_posix() for relative in files}
    stems = {relative.with_suffix("").as_posix() for relative in files}
    directories_shipped = {parent.as_posix() for relative in files for parent in relative.parents}

    problems: list[str] = []
    for relative in files:
        if relative.suffix != MARKDOWN_SUFFIX:
            continue
        text = (root / relative).read_text(encoding="utf-8", errors="replace")
        named = dict.fromkeys(match.group("path").rstrip("/") for match in pattern.finditer(text))
        for path in named:
            if path in shipped or path in stems or path in directories_shipped:
                continue
            problems.append(f"'{relative.as_posix()}' names '{path}', which the candidate does not ship")
    return problems
