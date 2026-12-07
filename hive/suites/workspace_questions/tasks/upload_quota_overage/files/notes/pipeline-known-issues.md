# Usage pipeline: known issues

- The exporter writes one JSON object per line to `usage/<YYYY-MM>.jsonl`, but it rotates files
  late, so the first minutes of a new month can land in the previous month's file. Always go by
  each event's `ts` (UTC), not by which file it is in.
- `bytes` is the size of the object for both `put` and `delete` events.
