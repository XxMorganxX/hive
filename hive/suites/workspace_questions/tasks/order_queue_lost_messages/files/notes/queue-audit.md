# Order queue audit, 20 November 2026

Customers reported orders that were paid but never fulfilled. This audit counts orders that the
queue lost between 09:00 and the snapshot at 13:00 UTC.

- Both API instances publish orders; their logs are in `producers/`, one per instance, in
  different formats. Message ids are unique across instances.
- Only messages on the `orders` topic are orders. `orders-audit` is a copy stream read by another
  team's consumer and is not in scope.
- The fulfillment consumer's log is `consumers/fulfillment.log`. A message is done once the
  consumer logs an `ack` for it. `received` alone is not enough (the worker may crash before it
  acks), and `nack` means the attempt failed; a nacked message that is later redelivered and
  acked is done.
- A message is **lost** if it was published to `orders` and never acked.
- Messages published in the last 10 minutes before the snapshot (at or after
  12:50:00 UTC) may still be in flight. Leave them out of the audit.
