# Release 1.4.2: download report

Release 1.4.2 went out on 3 November 2026. Product wants to know how many distinct machines have
downloaded it, measured by client IP address.

How to count:

- Downloads are served by two edge servers behind one DNS name, so a client can show up on either
  or both. Their logs are under `logs/edge-a/` and `logs/edge-b/`, in different formats.
- A download is a `GET` of a file under `/downloads/` whose file name contains `1.4.2`, answered
  with status `200`. That covers every file of the release, the archives and the `.sha256`
  checksum file alike: some installers fetch only the checksum to verify a copy from a mirror.
  `HEAD` requests, `304 Not Modified` and errors are not downloads.
- Our own uptime monitor fetches the checksum file from both edges; its addresses are listed in
  `config/monitoring.ini` and must not be counted.
