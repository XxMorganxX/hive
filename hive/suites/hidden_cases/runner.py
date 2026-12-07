"""Hidden-case runner for the python_functions and bug_fix suites. Runs in its own process, never in the grader's.

Usage: python -I runner.py <entry module path> <cases path> <function name>

Agent-written code can loop forever, crash the interpreter or print anything, so the
grader runs it here, in a separate process it can time out and kill. This script is
stdlib only and imports nothing from HIVE, because `-I` keeps HIVE off `sys.path`.

The entry module is imported under its own name (its file stem), with its directory first on
`sys.path`, so helper modules copied next to it import the way they would under
`python <entry module>`. That directory holds only the grader's copies of the files a task
ships, never the cases.

It prints exactly two JSON lines to the original stdout. The first, written once the cases
are loaded and before any of the solution's code runs, says the runner itself is working:
    {"ready": true, "cases": m}
The grader treats a run without it as its own fault (P8: a grader_error, never a 0), and
the solution can't remove it, because it can only run after the line is written. The second
is the result:
    {"passed": n, "total": m, "failures": ["wrong answer" | "<ExceptionType>", ...]}
plus an "error" key when the solution could not be loaded at all. It never prints case
inputs or expected values, and it is not a sandbox: it only keeps honest mistakes
(prints, crashes, wrong types) from corrupting the result. Code under test shares this
process, so it could write a result line of its own; that limit is documented in verifier.py.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from typing import Any


def _strictly_equal(actual: Any, expected: Any) -> bool:
    # bool is a subclass of int in Python, so 1 == True; a function specified to return
    # a bool must return one, and one returning a count must not return True.
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(map(_strictly_equal, actual, expected))
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_strictly_equal(actual[k], expected[k]) for k in actual)
    return actual == expected


def _matches(actual: Any, expected: Any) -> bool:
    # Expected values come from JSON, so compare in JSON terms: tuples become lists. The
    # round trip also strips subclasses, so a returned object can't fake equality via __eq__.
    try:
        normalized = json.loads(json.dumps(actual))
    except (TypeError, ValueError, RecursionError):
        return False
    return _strictly_equal(normalized, expected)


def _silence_stdout() -> Any:
    """Point fd 1 at /dev/null and return a private stream on the original stdout.

    Redirecting the file descriptor, not just sys.stdout, also silences print(),
    sys.__stdout__ and os.write(1, ...) from the solution, so only the result line
    reaches the grader.
    """
    sys.stdout.flush()
    result_stream = os.fdopen(os.dup(1), "w")
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.close(devnull)
    return result_stream


def run(solution_path: str, cases: list[dict[str, Any]], function_name: str) -> dict[str, Any]:
    total = len(cases)
    module_name = os.path.splitext(os.path.basename(solution_path))[0]
    spec = importlib.util.spec_from_file_location(module_name, solution_path)
    if spec is None or spec.loader is None:
        return {"passed": 0, "total": total, "failures": [], "error": "solution could not be loaded"}
    # `-I` leaves the script's directory off sys.path; put the entry module's there instead, and
    # register the module before running it, so a helper that imports it back gets this same
    # module object rather than a second copy.
    sys.path.insert(0, os.path.dirname(os.path.abspath(solution_path)))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException as error:  # SystemExit and friends too: any import-time exit is a failed load
        return {"passed": 0, "total": total, "failures": [], "error": type(error).__name__}

    function = getattr(module, function_name, None)
    if not callable(function):
        return {"passed": 0, "total": total, "failures": [], "error": f"function {function_name} not defined"}

    passed = 0
    failures: list[str] = []
    for case in cases:
        try:
            actual = function(*case.get("args", []), **case.get("kwargs", {}))
        except BaseException as error:
            failures.append(type(error).__name__)
            continue
        if _matches(actual, case["expected"]):
            passed += 1
        else:
            failures.append("wrong answer")
    return {"passed": passed, "total": total, "failures": failures}


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: runner.py <entry module path> <cases path> <function name>", file=sys.stderr)
        return 2
    solution_path, cases_path, function_name = argv[1:]
    with open(cases_path, encoding="utf-8") as cases_file:
        cases = json.load(cases_file)
    # The solution runs in this process: don't hand it the cases path or leave bytecode behind.
    sys.argv = [argv[0]]
    sys.dont_write_bytecode = True
    result_stream = _silence_stdout()
    result_stream.write(json.dumps({"ready": True, "cases": len(cases)}) + "\n")
    result_stream.flush()
    result = run(solution_path, cases, function_name)
    result_stream.write(json.dumps(result) + "\n")
    result_stream.flush()
    return 0


if __name__ == "__main__":
    exit_code = main(sys.argv)
    # Skip interpreter shutdown: threads or atexit hooks the solution left behind must not
    # hold the process open after the result is written.
    sys.stderr.flush()
    os._exit(exit_code)
