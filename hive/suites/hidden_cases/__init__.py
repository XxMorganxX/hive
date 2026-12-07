"""Hidden-case grading shared by python_functions and bug_fix: see verifier.py and runner.py.

This is a grader, not a suite: it is not registered and owns no tasks.
"""

from hive.suites.hidden_cases.verifier import (
    CASES_FILE,
    DEFAULT_GRADE_TIMEOUT_S,
    RUNNER,
    GraderError,
    VERIFIER_IMAGE,
    HiddenCases,
    HiddenCaseVerifier,
    copy_graded_files,
    grade_timeout_setting,
    load_cases,
)

__all__ = [
    "CASES_FILE",
    "DEFAULT_GRADE_TIMEOUT_S",
    "RUNNER",
    "GraderError",
    "VERIFIER_IMAGE",
    "HiddenCaseVerifier",
    "HiddenCases",
    "copy_graded_files",
    "grade_timeout_setting",
    "load_cases",
]
