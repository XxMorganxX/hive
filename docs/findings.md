# HIVE: what we found

A plain-language record of the experiments, written for the final report. It is updated as results come in. Detailed logs: [tasks/research-oversight.md](../tasks/research-oversight.md) (the runs, decisions and spend), [tasks/pi-team-topologies.md](../tasks/pi-team-topologies.md) (the team design) and [tasks/eval-sets-and-first-climb.md](../tasks/eval-sets-and-first-climb.md) (the problem sets). Raw results are under `experience/` (not in git).

*Status: in progress (started 2026-12-07).*

## The question

Can an AI "coach" improve how an AI coding agent is set up (its harness), and especially how a *team* of agents is organized, compared with one plain agent and with hand-designed teams? The AI model itself never changes; only the setup around it does.

## The setup in one paragraph

The agent is Pi, an open-source coding agent, running OpenAI's small model `gpt-5-nano`. It attempts problems from three sets of 50:
- **write a function** from a description;
- **fix a planted bug** from a symptom report;
- **answer a question** by digging through several files.

Each attempt runs in a sealed container that can only reach the model, so it can't see the answers or cheat. Grading is automatic. The coach is Claude Code. It reads how the agent did, including full records of every attempt, and proposes one change at a time. A change is kept only if the score rises by more than chance alone would explain. Each set is split into practice problems (used for improving), spare problems, and a final exam that is used only once at the end.

## Results so far

### Week 2–3: the baseline (plain Pi)

| Problem set | First version | After rewriting | Status |
|---|---|---|---|
| Write a function | 94% | **about 71%** (practice split) | At the top of the useful range |
| Fix a bug | 84% | **about 67%** | In range |
| Answer from files | 31% | not rewritten | In range |

- Each attempt costs a tenth of a cent to a third of a cent and takes about 25 seconds.
- Scoring plain Pi on everything cost about $0.50.
- The problem authors' own difficulty labels were far too pessimistic: the small model solved almost every problem rated "hard".

**How the problem sets were made harder.**
- We replaced 49 function problems (two rounds: 33, then 16) and 32 bug problems (20, then 12).
- Each new problem was based on evidence of what actually trips this model.
- The biggest finding there: **the agent writes its code once and almost never runs it.** It ran its own code in 2 of 150 tries. So a problem is hard only when the natural first draft gets one rule wrong *and* that rule affects most of the hidden checks.
- Every new problem was solved perfectly by an independent reviewer who saw only its description, so the problems are fair, not tricky.
- Difficulty labels now come from how often plain Pi actually solves each problem.

### The luck meter (noise floor)

Running the *same* unchanged agent several times gives different scores, just from chance.
- On "answer from files", five identical runs scored between 24% and 39%. So a change has to gain about 16 points before we can call it real rather than luck.
- To make the test more sensitive, we give each problem 5 tries instead of 3.
- A single problem's score from 3 tries is very unreliable. Some problems jumped from 33% to 100% between two identical rounds.

### Weeks 6–7: first team results (early, one try per problem)

We built four fixed team designs for Pi: manager-worker, hierarchical, peer-to-peer and self-splitting. A first test of the manager-worker team found a real failure.
- **Taking a tool away doesn't make an agent follow its role.** The manager isn't given the file-editing tools, so it is supposed to hand all changes to workers. But it still had a command line. In 3 of 8 tries it skipped the workers and rewrote files through the command line, and the small model broke the files doing it. All 3 tries scored zero. Plain Pi never broke a file this way on the same problems.
- **Closing the loophole fixed it, in this small test.** We made one change, removing the command line from the manager. The team then handed off work in 8 of 8 tries and scored 91%, against 27% before. This is one try per problem, so it is a hint, not a result. The full 5-try comparison is running.
- Coordination is cheap. When the team does delegate, only about 5–15% of its tokens go to managing rather than working.
- The four original designs were frozen before any scored run and are reported as they are. The fixed version is a separate, clearly labelled "refined" design.

## Things that went wrong, and what we learned

- The first real run failed because the OpenAI account had no billing. The system recorded it correctly as a "quota" error and didn't score it as a wrong answer. That's the behavior we want.
- **A problem was missing a file in git.** An ignore rule meant for run outputs also hid one problem's data folder. Every fresh copy of the project had an unanswerable problem, and plain Pi scored 0 on it every time. The test suite missed it because the original laptop folder still had the file. Fixed, and the affected measurements were redone. Lesson: always test from a fresh copy.
- **A time limit wasn't enforced.** A few tries that hung waiting on OpenAI ran 20–35 minutes despite a 5-minute limit. Fixed: every call to OpenAI now has a hard deadline.
- **The coach works end to end.** In a first one-round test, it proposed a sensible change and cited evidence from the records, and the change was correctly rejected because there was no room to improve.
- **The disk filled up.** The agent's activity logs repeated the whole message on every word it streamed, so the files grew with the square of the answer length. One log was 39 MB for a conversation that is 44 KB on its own, and the logs totalled 58 GB. The runs stopped. The logs no longer save that repetition, and the old ones were compressed without losing anything (58 GB became 6 GB). Lesson: check how fast output grows before running at scale.
