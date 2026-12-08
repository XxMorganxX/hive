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
- With 3 tries per problem, five identical runs on "answer from files" scored between 24% and 39%. A change would have had to gain about 16 points to count as real.
- With 5 tries per problem, the bar drops to about 7–10 points: 7.3 on "answer from files" (plain Pi averages 32%), 7.6 on "write a function" (72%) and 9.5 on "fix a bug" (68%). Each experiment uses its own problem set's bar.
- A single problem's score from 3 tries is very unreliable. Some problems jumped from 33% to 100% between two identical rounds.

### Weeks 6–7: teams of agents vs. one agent (bug-fixing problems)

We built four fixed team designs for Pi and froze them before scoring: manager-worker, hierarchical, peer-to-peer and self-splitting. Each was scored like plain Pi: 30 problems, 5 tries each, then once on the 12 held-back problems. The arms ran one at a time so their speeds compare fairly.

| Design | Score | Cost per try vs. one agent | Typical time per try |
|---|---|---|---|
| One agent (plain Pi) | 70% | 1× | 25 s |
| Manager-worker | 63% | 1.7× | 41 s |
| Manager-worker, refined | 69% | 1.7× | 41 s |
| Hierarchical | 51% | 1.7× | 39 s |
| Peer-to-peer | 63% | 3.4× | 39 s |
| Self-splitting | 73% | 1× | 25 s |

What this says:
- **No team beat a single agent.** The differences are within luck (about 9 points on this problem set), except hierarchical, which is clearly worse. Teams cost up to 3.4 times as much and take about 1.6 times as long.
- **Given the choice, the model never splits the work.** The self-splitting team may hand work to helpers but did so in 0 of 150 tries. In practice it *is* the single agent, which is why its numbers match.
- **Taking a tool away doesn't make an agent follow its role.** The manager has no file-editing tools, so that it hands changes to workers. But it still had a command line, and in a third of tries it skipped the workers and did the work itself, badly: 45% in those tries against 72% when it delegated. (An early 8-try test suggested broken files were the cause. At full scale they were rare; the solo work was just weaker.)
- **Closing that loophole helped, but only up to the single agent's level.** Removing the manager's command line made it delegate in 145 of 150 tries, and the score rose 6 points (10 on the held-back problems). That's near the luck threshold, so it's suggestive. Even with full delegation, the team only matches one agent.
- Coordination is cheap in tokens: 8–18% of a team's tokens go to managing. The extra cost comes from more agents doing overlapping work.
- The four original designs are reported as frozen. The refined one is a separate, clearly labelled design.

## Things that went wrong, and what we learned

- The first real run failed because the OpenAI account had no billing. The system recorded it correctly as a "quota" error and didn't score it as a wrong answer. That's the behavior we want.
- **A problem was missing a file in git.** An ignore rule meant for run outputs also hid one problem's data folder. Every fresh copy of the project had an unanswerable problem, and plain Pi scored 0 on it every time. The test suite missed it because the original laptop folder still had the file. Fixed, and the affected measurements were redone. Lesson: always test from a fresh copy.
- **A time limit wasn't enforced.** A few tries that hung waiting on OpenAI ran 20–35 minutes despite a 5-minute limit. Fixed: every call to OpenAI now has a hard deadline.
- **The coach works end to end.** In a first one-round test, it proposed a sensible change and cited evidence from the records, and the change was correctly rejected because there was no room to improve.
- **The disk filled up.** The agent's activity logs repeated the whole message on every word it streamed, so the files grew with the square of the answer length. One log was 39 MB for a conversation that is 44 KB on its own, and the logs totalled 58 GB. The runs stopped. The logs no longer save that repetition, and the old ones were compressed without losing anything (58 GB became 6 GB). Lesson: check how fast output grows before running at scale.
