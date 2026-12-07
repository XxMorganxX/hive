# VPN capacity review

We size the VPN concentrator by the peak number of **user** sessions connected at the same time.

- `logs/vpn.log` is the current day's log; the previous day is rotated to `logs/vpn.log.1` at
  00:00 UTC. A session that was connected before midnight stays connected after it until its
  end line, wherever that line is.
- A session starts with its `event=connect` line and ends with an `event=disconnect` or
  `event=timeout` line carrying the same `session=` id. A session with no end line in the logs is
  still connected when the logs end.
- Service tunnels (users starting with `svc-`) are excluded from capacity counts.
- When a client roams, its old session ends and a new one connects in the same second. A session
  that ends at a given second is no longer counted at that second, so a roaming client counts once.
- Known issue: the log shipper sometimes writes the same line twice. Treat duplicates as one line.
