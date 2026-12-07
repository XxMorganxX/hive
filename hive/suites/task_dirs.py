"""Loading rules shared by the suites whose tasks are one directory each with a task.toml.

python_functions, bug_fix and workspace_questions all keep a task in tasks/<task-id>/, and
an author adds a task by adding a directory and nothing else. The rules every such task
obeys (the id, the split, the difficulty, the theme, no unknown keys) live here once, so the
three loaders, the authoring checks (hive/suites/task_checks.py) and the split dealer
(hive/suites/split_dealing.py) can't disagree about them.

The difficulty and the theme exist only to deal splits: they stratify search, validation and
held-out, and are never shown to the agent or the overseer. Each suite declares its own themes.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

from hive.contracts import SPLITS, Split

TASK_TOML = "task.toml"
DIFFICULTIES = ("easy", "medium", "hard")
# snake_case, so an id is also a valid directory name, Python identifier and TOML bare key.
TASK_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{2,47}")
# Left behind by running code or browsing a task directory while authoring; never part of a task.
IGNORED_NAMES = frozenset({"__pycache__", ".DS_Store"})
IGNORED_SUFFIXES = frozenset({".pyc"})


class TaskLabels(NamedTuple):
    """The labels a task's split is dealt from (hive/suites/split_dealing.py)."""

    id: str
    difficulty: str
    theme: str


def task_directories(tasks_dir: Path) -> list[Path]:
    """Every task directory, sorted by id. Names starting with "." or "_" are ignored (drafts, caches)."""
    if not tasks_dir.is_dir():
        raise ValueError(f"tasks_dir {tasks_dir} is not a directory")
    task_dirs = sorted(p for p in tasks_dir.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))
    if not task_dirs:
        raise ValueError(f"no tasks found in {tasks_dir}")
    return task_dirs


def read_task_toml(
    task_dir: Path, *, required_files: Iterable[str], allowed_keys: Iterable[str], themes: Iterable[str]
) -> dict[str, Any]:
    """task.toml of one task, after the checks every directory-per-task suite shares."""
    task_id = task_dir.name
    if not TASK_ID_PATTERN.fullmatch(task_id):
        raise ValueError(
            f"task {task_id!r}: the directory name is the task id and must be snake_case, 3-48 characters "
            f"(pattern {TASK_ID_PATTERN.pattern})"
        )
    for file_name in required_files:
        if not (task_dir / file_name).exists():
            raise ValueError(f"task {task_id!r}: missing {file_name}")
    config = _parse_task_toml(task_dir)
    unknown = sorted(set(config) - set(allowed_keys))
    if unknown:
        raise ValueError(f"task {task_id!r}: unknown {TASK_TOML} key(s) {', '.join(unknown)}")
    _check_shared_keys(config, task_id, tuple(themes))
    return config


def read_task_labels(task_dir: Path, *, themes: Iterable[str]) -> tuple[Split, TaskLabels]:
    """(the split task.toml names, the labels to deal from), reading only the keys dealing needs.

    The split tooling uses this rather than loading the whole suite, so one task's broken
    fixture never stops the split table from being printed.
    """
    task_id = task_dir.name
    config = _parse_task_toml(task_dir)
    _check_shared_keys(config, task_id, tuple(themes))
    labels = TaskLabels(id=task_id, difficulty=required_difficulty(config, task_id), theme=config["theme"])
    return config["split"], labels


def _parse_task_toml(task_dir: Path) -> dict[str, Any]:
    try:
        return tomllib.loads((task_dir / TASK_TOML).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"task {task_dir.name!r}: {TASK_TOML} is not valid TOML: {error}") from error
    except OSError as error:
        raise ValueError(f"task {task_dir.name!r}: cannot read {TASK_TOML}: {error}") from error


def _check_shared_keys(config: dict[str, Any], task_id: str, themes: tuple[str, ...]) -> None:
    # The directory name is the id, so ids are unique by construction; task.toml must agree.
    if config.get("id") != task_id:
        raise ValueError(f"task {task_id!r}: {TASK_TOML} id {config.get('id')!r} does not match its directory name")
    if config.get("split") not in SPLITS:
        raise ValueError(f"task {task_id!r}: split {config.get('split')!r} is not one of {SPLITS}")
    difficulty = config.get("difficulty")
    if difficulty is not None and difficulty not in DIFFICULTIES:
        raise ValueError(f"task {task_id!r}: difficulty {difficulty!r} is not one of {DIFFICULTIES}")
    theme = config.get("theme")
    if theme is None:
        raise ValueError(f"task {task_id!r}: 'theme' is required, one of {', '.join(themes)}")
    if theme not in themes:
        raise ValueError(f"task {task_id!r}: theme {theme!r} is not one of {', '.join(themes)}")


def required_text(config: dict[str, Any], key: str, task_id: str) -> str:
    value = config.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"task {task_id!r}: {key!r} must be a non-empty string")
    return value.strip()


def required_difficulty(config: dict[str, Any], task_id: str) -> str:
    if config.get("difficulty") is None:
        raise ValueError(f"task {task_id!r}: 'difficulty' is required, one of {DIFFICULTIES}")
    return config["difficulty"]


def read_text_tree(root: Path, task_id: str) -> dict[str, str]:
    """Relative POSIX path -> UTF-8 text for every file under root (a task's src/, fix/ or files/).

    Symbolic links are refused: a task's files must be its own, never a pointer elsewhere on
    the author's disk.
    """
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if IGNORED_NAMES.intersection(relative.parts) or path.suffix in IGNORED_SUFFIXES:
            continue
        shown = f"{root.name}/{relative.as_posix()}"
        if path.is_symlink():
            raise ValueError(f"task {task_id!r}: {shown} is a symbolic link")
        if path.is_dir():
            continue
        try:
            files[relative.as_posix()] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"task {task_id!r}: {shown} is not UTF-8 text") from error
    return files
