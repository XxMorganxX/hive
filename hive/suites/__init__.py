"""Evaluation suites: one subpackage per use case. Each owns its tasks, splits, grader and metric.

Shared by several suites, and not suites themselves: hidden_cases/ (the hidden-case verifier of
python_functions and bug_fix), answer_matching.py (the ANSWER-line grader of exact_answer and
workspace_questions), task_dirs.py (the directory-per-task loading rules) and task_checks.py
(the per-task authoring checks behind scripts/check-suite-tasks.py).
"""
