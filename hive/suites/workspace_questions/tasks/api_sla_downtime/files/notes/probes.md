# Probe logs

- `monitoring/probe-us.log`: text lines, `<timestamp UTC> probe-us target=<target> state=<down|up> ...`.
- `monitoring/probe-eu.jsonl`: one JSON object per line; `ts` is Unix epoch seconds (UTC) and `event`
  is `down`, `up` or `heartbeat`.
- Both logs run from 28 September to 2 November 2026 and include heartbeat lines.
