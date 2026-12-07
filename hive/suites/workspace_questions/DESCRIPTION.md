# Suite: workspace_questions

Each task asks one question about a small collection of files, and the answer has to be put together from several of them.

## What a task looks like

- The agent's working directory starts with a tree of fixture files: application and access logs, CSV exports, JSON, TOML and INI configuration, and plain-text or markdown notes. A task has from two to a few dozen files, up to a few hundred kilobytes in all, so some files are too long to take in at a glance.
- The **instruction** is the question plus a request to end the reply with an answer line. The question does not say which files to read.
- Answering takes several steps: finding the files that matter, reading the right parts of them, and combining facts across files, for example looking an identifier up in one file and counting or summing matching records in another. Notes and configs can change how the data should be read (a time window, a unit, an exclusion, a renamed entity), and missing one of those is the usual way to get a task wrong.
- Every answer is determined by the files alone. No outside knowledge or network access is needed.
- Some answers are numbers and some are short text (a name, an identifier, a date).

## Answer format

The agent's instruction asks it to end its reply with one final line:

```
ANSWER: <answer>
```

Only the agent's final text is graded. Reasoning, commands and file contents before that line are allowed and ignored. Changes the agent makes to the files have no effect on the grade.

## Grading rules

{answer_grading_rules}

## Metric

**Accuracy.** Each trial scores 1.0 if its parsed answer is correct and 0.0 otherwise. A candidate's score is the mean over tasks and trials, with errored trials counted as 0. Higher is better.
