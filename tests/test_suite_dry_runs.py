"""Zero-spend dry runs of the whole loop on bug_fix and workspace_questions (scripted agent, null overseer).

The existing suites' dry runs are in test_cli.py; these follow the same pattern for the new suites.
"""

import json
from pathlib import Path

import pytest

from hive.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["dryrun-bug-fix", "dryrun-workspace-questions"])
def test_dry_run_completes_with_a_mid_range_seed(name, tmp_path, capsys):
    code = main(["run", str(REPO_ROOT / "experiments" / f"{name}.toml"), "--output-dir", str(tmp_path), "--run-id", "t"])
    assert code == 0, capsys.readouterr().err
    summary = json.loads((tmp_path / name / "t" / "summary.json").read_text())
    assert summary["stopped_reason"] == "completed"
    assert 0.0 < summary["seed_search_score"] < 1.0
    assert [row["status"] for row in summary["generations"]] == ["evaluated", "evaluated"]
