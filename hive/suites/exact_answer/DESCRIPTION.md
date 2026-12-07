# Suite: exact_answer

## What the tasks are like

Each task is one short, self-contained question with a single unambiguous answer. No files, tools or outside lookups are needed. The questions are the kind a small model gets wrong some of the time through careless reasoning, not missing knowledge:

- counting how often a letter appears in a word or phrase;
- small multi-step arithmetic;
- day-of-week and calendar-date arithmetic from a stated reference point;
- unit conversion;
- short logic puzzles with one consistent solution;
- reversing a string character by character;
- rate and work word problems.

Some answers are numbers and some are short text (a word, a name, a date or a string).

## Answer format

The agent's instruction is the question plus a request to end its reply with one final line:

```
ANSWER: <answer>
```

Only the agent's final text is graded. Reasoning before that line is allowed and ignored.

## Grading rules

{answer_grading_rules}

## Metric

**Accuracy.** Each trial scores 1.0 if its parsed answer is correct and 0.0 otherwise. A candidate's score is the mean over tasks and trials, with errored trials counted as 0. Higher is better.
