# HIVE: notes for coding agents

Read [docs/FOUNDING_PRINCIPLES.md](docs/FOUNDING_PRINCIPLES.md) before changing the controller, the graders, the selection rule or the overseer. Working logs live in [tasks/](tasks/), one file per piece of work.

## Open follow-ups: check this before starting anything new

The four Harness² items have shipped ([tasks/harness2-adoptions.md](tasks/harness2-adoptions.md), [tasks/container-isolation.md](tasks/container-isolation.md)). These are what they left open. When a task touches the area named, read the linked log first and either do the item or note in the log why it's still deferred.

| Item | Area | Log |
|---|---|---|
| First real containerized trial (`hive eval experiments/pi-exact-answer.toml --trials 1`); needs `OPENAI_API_KEY` | sandbox, gateway | [container-isolation.md](tasks/container-isolation.md) |
| `python_functions` solution can forge its own result line inside the verifier container | suite grading (P2) | [container-isolation.md](tasks/container-isolation.md) |
| Raw-socket egress is blocked but not logged; Linux engines need `host-gateway` and a different gateway bind | sandbox | [container-isolation.md](tasks/container-isolation.md) |
| Scale the promotion margin with the number of scopes, or wait for the lower-bound rule | selection (P9) | [harness2-adoptions.md](tasks/harness2-adoptions.md) §2 |
| Check the 50 MB attempt-evidence cap against real Pi traces; parallel scoped proposals | loop brief | [harness2-adoptions.md](tasks/harness2-adoptions.md) §1–2 |

Other deferred work (noise-floor run, lower-bound selection, valve diversity, topology compiler) is listed under "Out of scope" in [tasks/scaffold-contracts-and-loop.md](tasks/scaffold-contracts-and-loop.md).

When an item is done, remove its row here and log it in its task file.
