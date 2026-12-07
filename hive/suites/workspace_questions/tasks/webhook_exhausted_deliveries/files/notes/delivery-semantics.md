# Webhook delivery semantics

- Each webhook event is delivered to one endpoint. The dispatcher logs one `delivery` line per
  attempt, numbered from 1, in the log file for the UTC day of that attempt. Retries of an event
  can therefore land in the next day's file.
- An attempt succeeds when its status is 2xx. Anything else is a failure, including `timeout`,
  redirects (3xx) and 429.
- The dispatcher stops at the first successful attempt. If every attempt up to the configured
  maximum fails, the event is **exhausted** and is dropped.
- An event whose attempts so far have all failed but that has not yet used all of its attempts is
  still pending, not exhausted. The logs end at 2026-11-18 23:59:59 UTC.
- Known issue: the log shipper occasionally writes the same line twice. A duplicated line is still
  one attempt.
