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

| Problem set | Plain Pi's score | What it means |
|---|---|---|
| Write a function | 94% (all 50) | Too easy to show improvement. Being replaced with harder problems. |
| Fix a bug | 84% (all 50) | Too easy. Being replaced with harder problems. |
| Answer from files | 31% (30 practice problems) | In the useful range (30–70%). |

- Each attempt costs a tenth of a cent to a third of a cent and takes about 25 seconds.
- Scoring plain Pi on everything cost about $0.50.
- The problem authors' own difficulty labels were far too pessimistic: the small model solved almost every problem rated "hard".

## Things that went wrong, and what we learned

- The first real run failed because the OpenAI account had no billing. The system recorded it correctly as a "quota" error and didn't score it as a wrong answer. That's the behavior we want.
