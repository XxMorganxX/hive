# Draft python_functions tasks written for gpt-5.4-nano

These tasks are **not part of the suite**. They were written on 2026-12-16 to replace always-solved `python_functions` tasks after `gpt-5-nano` was retired and `gpt-5.4-nano` (reasoning effort `low`) scored the suite at about 0.93. The attempt stopped short of the 30–70% band; the story is in [tasks/rerun-gpt-5-4-nano.md](../../../tasks/rerun-gpt-5-4-nano.md) and week 9 of [findings.md](../../findings.md).

Each directory is a complete task in the suite's format ([AUTHORING.md](../../../hive/suites/python_functions/AUTHORING.md)) and passes:

```bash
uv run python scripts/check-suite-tasks.py python_functions --tasks-dir docs/research/harder-python-functions-gpt-5.4-nano/accepted
uv run python scripts/check-suite-tasks.py python_functions --tasks-dir docs/research/harder-python-functions-gpt-5.4-nano/borderline
```

Probe means are the Pi seed on gpt-5.4-nano, low, mean share of hidden cases passed, 3–9 trials each. Every task is labelled `hard` with split `search`; a real labelling and split deal happens only when tasks join the suite.

## accepted (probe mean 0.10–0.40)

| task | theme | probe mean | what trips the seed |
|---|---|---|---|
| `min_bracket_insertions` | escapes_patterns | 0.20 | the usual matching stack is wrong for the fewest insertions over several bracket types; it needs an interval DP |
| `parse_yaml_subset` | parsing | 0.31 | a `key:` followed by `- ` items at the same indent is a list; first drafts pull the following keys into it |
| `split_multipart_body` | parsing | 0.33 | the line break before a delimiter belongs to the delimiter, not the part's content |
| `drone_battery_route` | rule_simulation | 0.28 | chargers refill the battery, so a most-charge-first search returns the wrong route |
| `dungeon_most_health` | rule_simulation | 0.31 | fountains restore health, so health isn't monotone; same trap family as `drone_battery_route` |
| `cheapest_bus_journey` | numbers_money | 0.29 | a free-transfer window makes a dearer, earlier arrival better; one label per stop and ticket loses it |

## borderline (about 0.55)

| task | theme | probe mean | note |
|---|---|---|---|
| `sunday_week_minutes` | dates_intervals | 0.61 | failures are the intended rule (the year of a week that doesn't contain Jan 1) |
| `cheapest_radio_cover` | nested_data | 0.54 | two of three failures were misreads of the nested input, not the intended tree DP |

## Not reviewed yet

No independent blind solve has been done on these. Before any of them joins the suite: solve each from its description alone and grade the solution through the same check; check `cheapest_bus_journey`'s theme (it is a graph search filed under `numbers_money`); decide whether `drone_battery_route` and `dungeon_most_health` are too close to sit in different splits.
