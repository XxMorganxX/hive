"""Every tunable of the run console, in one place. The page reads POLL_INTERVAL_S from the API."""

DEFAULT_HOST = "127.0.0.1"  # loopback only: the console serves file paths and overseer rationales
DEFAULT_PORT = 8765
DEFAULT_EXPERIENCE_DIR = "experience"  # relative to the working directory, as the experiment configs' output_dir

# How often an open page re-reads a run that is still going. Trials take seconds to minutes, so
# five seconds is live enough without re-reading hundreds of outcome files more than needed.
POLL_INTERVAL_S = 5

# A run with no new file for this long is shown as possibly killed: SIGKILL leaves run_meta.json
# saying it never ended. Thirty minutes is above the slowest quiet stretch a healthy run has, an
# overseer proposal (claude_code's default timeout is 900 s) followed by a trial (300 s).
STALE_AFTER_S = 30 * 60

# How many characters of an overseer rationale's first line the proposals table shows.
SUMMARY_MAX_CHARS = 160
