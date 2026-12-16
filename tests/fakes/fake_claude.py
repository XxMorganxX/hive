"""A stand-in for the `claude` CLI, so overseer tests never call a real model.

It records how it was invoked, optionally edits the workspace the way Claude Code
would, and prints a result object shaped like `claude -p --output-format json`.

Environment:
- FAKE_CLAUDE_RECORD: path of a JSON file to write {"argv": [...], "cwd": "..."} to.
- FAKE_CLAUDE_MODE: which behaviour to simulate (default "edit"); see MODES below.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

RATIONALE = "## Observed\nAnswers lacked the final marker.\n\n## Changed\nAppended a reminder.\n\n## Why it should transfer\nEvery task needs the marker.\n"
RESULT_TEXT = "I appended a reminder to the system prompt."
COST_USD = 0.42
SESSION_ID = "0f6c2a8e-fake-4e1b-9a7d-000000000001"
USAGE = {"input_tokens": 1200, "output_tokens": 340, "cache_creation_input_tokens": 5000,
         "cache_read_input_tokens": 80000}
TRANSCRIPT_LINES = ['{"type": "user", "message": "brief"}', '{"type": "assistant", "message": "done"}']


def result_object(**overrides: object) -> dict[str, object]:
    result: dict[str, object] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": RESULT_TEXT,
        "total_cost_usd": COST_USD,
        "session_id": SESSION_ID,
        "num_turns": 7,
        "duration_ms": 12345,
        "duration_api_ms": 9000,
        "usage": dict(USAGE),
    }
    result.update(overrides)
    return result


def write_transcript(workspace: Path) -> None:
    """Where Claude Code keeps a session: <config dir>/projects/<cwd with non-alphanumerics as '-'>/<id>.jsonl.

    Only under $CLAUDE_CONFIG_DIR, so a test never writes into the real ~/.claude.
    """
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    if not config_dir or os.environ.get("FAKE_CLAUDE_NO_TRANSCRIPT"):
        return
    slug = re.sub(r"[^a-zA-Z0-9]", "-", str(workspace))
    project = Path(config_dir) / "projects" / slug
    project.mkdir(parents=True, exist_ok=True)
    (project / f"{SESSION_ID}.jsonl").write_text("\n".join(TRANSCRIPT_LINES) + "\n")


def edit_candidate(workspace: Path) -> None:
    (workspace / "candidate" / "APPEND_SYSTEM.md").write_text("Always end with ANSWER: <x>.\n")


def write_rationale(workspace: Path) -> None:
    (workspace / "RATIONALE.md").write_text(RATIONALE)


def write_citing_rationale(workspace: Path) -> None:
    """RATIONALE.md whose Observed part cites the first trial outcome in the evidence, as the prompt asks."""
    outcomes = sorted((workspace / "context" / "evidence").glob("*/*/outcome.json"))
    cited = outcomes[0].relative_to(workspace).as_posix() if outcomes else "context/evidence/none"
    (workspace / "RATIONALE.md").write_text(RATIONALE.replace("final marker.", f"final marker ({cited}:1-5)."))


def main() -> int:
    workspace = Path.cwd()
    record_path = os.environ.get("FAKE_CLAUDE_RECORD")
    if record_path:
        Path(record_path).write_text(json.dumps({"argv": sys.argv[1:], "cwd": str(workspace)}))

    mode = os.environ.get("FAKE_CLAUDE_MODE", "edit")
    print("fake claude stderr line", file=sys.stderr)
    write_transcript(workspace)

    if mode == "edit":
        edit_candidate(workspace)
        write_rationale(workspace)
        print(json.dumps(result_object()))
    elif mode == "edit_citing":
        edit_candidate(workspace)
        write_citing_rationale(workspace)
        print(json.dumps(result_object()))
    elif mode == "noop":
        print(json.dumps(result_object()))
    elif mode == "no_rationale":
        edit_candidate(workspace)
        print(json.dumps(result_object()))
    elif mode == "no_cost":
        edit_candidate(workspace)
        write_rationale(workspace)
        result = result_object()
        del result["total_cost_usd"]
        print(json.dumps(result))
    elif mode == "not_json":
        print("this is not json")
    elif mode == "is_error":
        print(json.dumps(result_object(is_error=True, subtype="error_max_budget_usd", result="budget exceeded")))
    elif mode == "exit_nonzero":
        print(json.dumps(result_object(total_cost_usd=0.1)))
        return 3
    elif mode == "sleep":
        time.sleep(30)
        print(json.dumps(result_object()))
    elif mode == "break_candidate":
        (workspace / "candidate" / "candidate.toml").write_text("this is = = not toml")
        write_rationale(workspace)
        print(json.dumps(result_object()))
    elif mode == "change_agent":
        manifest = workspace / "candidate" / "candidate.toml"
        manifest.write_text(manifest.read_text().replace('agent = "scripted"', 'agent = "other"'))
        write_rationale(workspace)
        print(json.dumps(result_object()))
    else:
        print(f"unknown FAKE_CLAUDE_MODE {mode!r}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
