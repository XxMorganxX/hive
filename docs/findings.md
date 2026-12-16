# HIVE: what we found

A plain-language record of the experiments, written for the final report. It is updated as results come in. Detailed logs: [tasks/research-oversight.md](../tasks/research-oversight.md) (the runs, decisions and spend), [tasks/pi-team-topologies.md](../tasks/pi-team-topologies.md) (the team design) and [tasks/eval-sets-and-first-climb.md](../tasks/eval-sets-and-first-climb.md) (the problem sets). Raw results are under `experience/` (not in git).

*Status: experiments complete for weeks 2–3 and 6–8 (2026-12-10). The trial model was retired before the last climb; see week 9 (2026-12-16). Total OpenAI spend $23.78: $18.37 through 2026-12-10 and $5.41 on 2026-12-16.*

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

### Weeks 6–7: the coach climbs

The coach got two problem sets. Each run had a **control arm** next to it: the same loop, except the "coach" hands back the unchanged setup every round. So the control shows what score jumps luck alone produces.
- "Answer from files" got 5 rounds.
- "Fix a bug" got 3 rounds; it was cut short to stay under the $20 budget.

| Round | Answer from files: coach's change | Control (no change) | Fix a bug: coach's change | Control (no change) |
|---|---|---|---|---|
| Start (plain Pi) | 33% | 32% | 70% | 70% |
| 1 | **39%** (a written checklist: read every note, compute with scripts) | 29% | 73% (an automatic check that each edited file still runs) | 67% |
| 2 | 37% (checklist + "verify your answer") | 33% | 72% (a bug-fixing checklist) | 70% |
| 3 | 35% (a forced "double-check" turn before finishing) | 27% | 71% (a forced "check the edge cases" turn) | 72% |
| 4 | not scored (see below) | 32% | – | – |
| 5 | 35% (a shorter checklist) | 30% | – | – |

**The coach's ideas were sensible and grounded in evidence.** Each proposal quoted the records it relied on, such as "the agent added up a 200-line file in its head and got it wrong". Two of its changes were small programs added to the agent, not just extra instructions.

**Nothing was kept, and the rule was right to keep nothing.** No change cleared the luck bar, so both runs ended with plain Pi.

**There's a hint of a small gain on "answer from files", but it isn't proven.**
- Every change the coach made there scored above every control score.
- We re-scored its best change once. It dropped from 39% to 36%, part of its first score was luck.
- Averaged over both measurements it is 38%, against plain Pi's 31% averaged over 7 measurements. That 7-point gain sits right at the luck bar.
- More rounds or more tries per problem would settle it.

**On "fix a bug" there is no sign of a gain.** The coach's scores sat inside the control's range.

### Week 8: one agent vs. fixed teams vs. the coached setup

"Fix a bug" problems, 5 tries per problem. "Varies" is how much a problem's result changes between tries; lower is more consistent.

| Setup | Practice score | Final exam | Cost per try | Typical / slow (90th percentile) time | Varies |
|---|---|---|---|---|---|
| One agent (plain Pi) | 70% | 75% | $0.0014 | 25 s / 41 s | 0.18–0.20 |
| Coached setup | = plain Pi (nothing was kept) | | | | |
| Coach's best change (not kept) | 71% (2 runs) | not taken | $0.0014 | 28 s / 44 s | 0.11, 0.16 |
| Self-splitting team | 73% | 78% | $0.0014 | 25 s / 41 s | 0.17 |
| Manager-worker, refined | 69% | 79% | $0.0024 | 41 s / 69 s | 0.22 |
| Manager-worker | 63% | 68% | $0.0024 | 41 s / 65 s | 0.26 |
| Peer-to-peer | 63% | 68% | $0.0048 | 39 s / 100 s | 0.25 |
| Hierarchical | 51% | 49% | $0.0024 | 39 s / 84 s | 0.20 |

Plain Pi's final-exam score averages two measurements, 78% and 72%. A single run's exam score moves by several points, so treat the 75–79% values as equal.

What this says:
- **On score, nothing beat one plain agent** by more than luck: not the teams, and not the coach. The setups that tie it either behave just like it (the self-splitting team never split) or cost more (the refined manager-worker team costs 1.7× and takes 1.6× as long).
- **On cost and speed, one agent wins.** Every real team costs 1.7–3.4× more per try. Each is 1.6× slower typically and up to 2.4× slower in its slow cases.
- **On consistency, the coach's change may help a little.** Its automatic "does the file still run" check had the lowest spread between tries (0.11 the first time, 0.16 on the re-run, against 0.18–0.20 over five runs of plain Pi). The first measurement overstated it. The effect is small, and we noticed it after the fact.
- **Why nothing wins, in one line:** this small model's main weakness is that it doesn't check its own work. Teams add more agents that also don't check. The coach's checklists and self-review turns push in the right direction, but by less than the luck margin of a 30-problem, 5-try test.

We did not test whether a coached setup specializes to its own problem set (scoring it on the other set's final exam): both runs ended with plain Pi, so there was nothing to test.

### Week 9: the model was retired, and its successor is too strong for the problem sets

The "write a function" climb was the last run we planned. When we started it on 2026-12-16, every attempt failed: OpenAI had retired `gpt-5-nano` ("model has been deprecated"). Nothing was spent, and the results above were all measured before the retirement. None of them can be re-run as they stand.

**The successor model solves almost everything.** The closest model still served is `gpt-5.4-nano`. We scored plain Pi on it with the same setup (reasoning effort "low"):

| Problem set | `gpt-5-nano` (the results above) | `gpt-5.4-nano` |
|---|---|---|
| Write a function | about 72% | **about 93%** (all 50 problems) |
| Fix a bug | about 68% | **90%** |
| Answer from files | about 32% | **79%** |

At these scores the coach has no room to show a gain, and a climb would be a test of nothing. The model also refuses the "minimal" reasoning level and the older `gpt-4.1-mini` refuses any reasoning setting, so turning the model down would have needed a change to how HIVE fixes the model. We didn't make it.

**Writing harder problems mostly failed.** Two problem-writing agents tried to replace 20 always-solved "write a function" problems. Each new problem had to be fair: precisely specified, solved by an independent reviewer from its description alone, and checked against plain Pi before it was kept. About 90 problems were written and measured; **6 landed in the target range** (plain Pi solving 10–40% of the hidden checks), and 2 more landed near 55%.
- The model now solves almost any precisely specified procedure: parsers, calendar rules, schedulers, text layout, encodings. Nearly all of the rest scored 65–100%.
- Even when a problem has a tempting wrong first draft, the model falls for it in about one try in three, which leaves the problem near 50%.
- Three kinds of trap still worked: a search where a resource refills along the way, so the obvious "best first" search is wrong; a rule about which part owns a line break or an indent that goes against habit; and matching several bracket types, where the usual stack method gives the wrong count.
- Swapping in the 6 (or 8) would lower plain Pi from 93% only to about 84% (82%). Reaching the 70% top of the useful range needs about 16, and most of them would be variations on the same three traps, which would make the final exam less independent of the practice problems.

We stopped there, within a $10 limit for this last step. The 8 problems are kept for future work in `docs/research/harder-python-functions-gpt-5.4-nano/`, outside the problem set.

**A climb on the original "write a function" set can't keep anything.** Before climbing the unchanged set on `gpt-5.4-nano`, we measured its luck meter (3 runs, 3 tries per problem). Plain Pi scored 96%, 90% and 89% (mean 92%), so a change must gain about 10 points to count as real. That puts the bar at 102%, above a perfect score: even a setup that solved every problem every time would be thrown out. We didn't run the climb, because its outcome was fixed before it started. So "write a function" never got a climb, and on this model it can't get a meaningful one without harder problems.

In all, 2026-12-16 cost $5.41 of OpenAI usage.

**What this says:** the problem sets measured the old model well, but a benchmark built to sit in the middle of one small model's range doesn't carry over to the next one. A newer small model jumped 20–50 points on all three sets. Any re-run needs problem sets rebuilt for the model it will use.

## Things that went wrong, and what we learned

- The first real run failed because the OpenAI account had no billing. The system recorded it correctly as a "quota" error and didn't score it as a wrong answer. That's the behavior we want.
- **A problem was missing a file in git.** An ignore rule meant for run outputs also hid one problem's data folder. Every fresh copy of the project had an unanswerable problem, and plain Pi scored 0 on it every time. The test suite missed it because the original laptop folder still had the file. Fixed, and the affected measurements were redone. Lesson: always test from a fresh copy.
- **A time limit wasn't enforced.** A few tries that hung waiting on OpenAI ran 20–35 minutes despite a 5-minute limit. Fixed: every call to OpenAI now has a hard deadline.
- **The coach works end to end.** In a first one-round test, it proposed a sensible change and cited evidence from the records, and the change was correctly rejected because there was no room to improve.
- **The coach cited a file it no longer had.** It sees full records from only the last two rounds, but summaries of all of them. In round 4 it cited a round-1 file. The rule that every claim must point to real evidence threw the proposal out unscored, wasting the run's most expensive proposal. Fixed: the summaries now say which records are still present.
- **Our spending counter counted some work twice**, because the coach's evidence folders hold copies of earlier attempts. It overstated spending by $1.57, which led us to shorten the bug-fixing climb from 5 to 3 rounds when 5 would have fit. Lesson: check a metric against a second source before acting on it.
- **The disk filled up.** The agent's activity logs repeated the whole message on every word it streamed, so the files grew with the square of the answer length. One log was 39 MB for a conversation that is 44 KB on its own, and the logs totalled 58 GB. The runs stopped. The logs no longer save that repetition, and the old ones were compressed without losing anything (58 GB became 6 GB). Lesson: check how fast output grows before running at scale.
