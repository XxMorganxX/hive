# Suite: bug_fix

Each task hands the agent a small Python program that has one planted bug, and describes the symptom in words. The agent must find the cause and fix it.

## What a task looks like

- The agent's working directory starts with the program: one module, or a module plus a few helper modules it imports. Some tasks also include notes or a changelog. The code is a few dozen to a few hundred lines.
- The **instruction** describes what goes wrong, the way a user or a colleague would report it: what they did, what they expected and what happened instead. It names the module and the function the hidden tests call, but not where the bug is. The cause may sit in a helper the entry function calls, not in the entry function itself.
- Each task has exactly one root cause. Fixing it may take an edit in more than one place.
- The agent must edit the existing files in place, keep every module, function name and signature, use only the Python standard library, and must not print or read input.

## How grading works

- After the run, the grader copies every `.py` file the task shipped from the working directory into a fresh temporary directory, imports the module the instruction names in a separate Python process (isolated mode, with a time limit) and calls the named function on a fixed set of hidden test cases. Files the agent created are not copied, so code in them is never run. A shipped file that was deleted, or replaced by a symbolic link, fails every case. The agent's final chat message is not graded.
- Each case passes when the return value, after a JSON round trip, equals the expected value. Tuples therefore compare equal to lists, and `True`/`False` must be real booleans, not `1`/`0`.
- A case fails as a **wrong answer** when the value differs or is not JSON-serializable, and fails with the **exception type name** when the call raises.
- If the code cannot be imported, or the function is not defined, every case fails. If grading exceeds the time limit (for example, an infinite loop), every case fails.
- The code as shipped fails at least one hidden case and usually passes many of them, so partial credit is the starting point, not a sign of progress. A fix that breaks behaviour that used to work loses those cases.
- The grade detail reports how many hidden cases passed and counts the failures by kind. It never shows the hidden inputs or expected values.

## Metric

A task's reward is the fraction of its hidden cases that pass, in [0, 1]. The suite score is the mean reward over tasks.
