"""Every extension or skill a candidate's Markdown names must ship in it (tasks/harness2-adoptions.md §3)."""

from pathlib import Path

from hive.agents.references import missing_reference_problems

DIRS = ("extensions", "skills")


def write(root: Path, files: dict[str, str]) -> Path:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_a_named_extension_that_ships_is_fine(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "The guard in extensions/guard.ts blocks rm.", "extensions/guard.ts": "x"})
    assert missing_reference_problems(root, DIRS) == []


def test_a_named_extension_that_does_not_ship_is_a_problem(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "Rely on extensions/guard.ts to block rm."})
    [problem] = missing_reference_problems(root, DIRS)
    assert "SYSTEM.md" in problem and "extensions/guard.ts" in problem


def test_a_named_skill_directory_must_ship(tmp_path):
    root = write(tmp_path, {"AGENTS.md": "Read skills/plan-first/SKILL.md first.", "skills/other/SKILL.md": "x"})
    [problem] = missing_reference_problems(root, DIRS)
    assert "skills/plan-first/SKILL.md" in problem


def test_a_virtual_absolute_path_is_checked_relative_to_the_candidate(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "Open /skills/plan-first/SKILL.md.", "skills/plan-first/SKILL.md": "x"})
    assert missing_reference_problems(root, DIRS) == []


def test_a_name_without_its_suffix_matches_the_shipped_file(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "The extensions/guard extension gates bash.", "extensions/guard.py": "x"})
    assert missing_reference_problems(root, DIRS) == []


def test_placeholders_globs_and_bare_directory_names_are_not_references(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "Put code in extensions/, e.g. extensions/<name>.ts or extensions/*.ts."})
    assert missing_reference_problems(root, DIRS) == []


def test_paths_inside_other_paths_and_urls_are_not_references(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "See https://example.com/skills/x and docs/extensions/y.md."})
    assert missing_reference_problems(root, DIRS) == []


def test_trailing_punctuation_is_not_part_of_the_name(tmp_path):
    root = write(tmp_path, {"SYSTEM.md": "Uses extensions/guard.ts.", "extensions/guard.ts": "x"})
    assert missing_reference_problems(root, DIRS) == []


def test_only_markdown_is_read(tmp_path):
    root = write(tmp_path, {"extensions/a.py": "# loads extensions/helper.py lazily\n"})
    assert missing_reference_problems(root, DIRS) == []


def test_skill_files_are_read_too(tmp_path):
    root = write(tmp_path, {"skills/plan/SKILL.md": "Then run extensions/check.ts."})
    [problem] = missing_reference_problems(root, DIRS)
    assert "skills/plan/SKILL.md" in problem
