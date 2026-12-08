"""Seeding runners into start waves."""


def finish_seconds(predicted: str | None) -> int | None:
    """A predicted finish time "H:MM:SS" in seconds, or None when the runner gave none."""
    if predicted is None:
        return None
    hours, minutes, seconds = (int(part) for part in predicted.split(":"))
    return hours * 3600 + minutes * 60 + seconds


def seed_order(runners: list[dict]) -> list[dict]:
    """The runners from fastest to slowest predicted finish.

    Runners with the same predicted finish keep registration order (the smaller
    "registered" number first). Runners who gave no predicted finish come after
    everyone who did, in registration order.
    """

    def key(runner: dict) -> tuple:
        seconds = finish_seconds(runner["predicted"])
        return (seconds is None, seconds or 0, runner["registered"])

    return sorted(runners, key=key)


def wave_sizes(runner_count: int, wave_count: int) -> list[int]:
    """How many runners go in each wave, first wave first.

    Every runner is in exactly one wave and the sizes differ by at most one.
    When the runners don't divide evenly, the bigger waves are the last ones,
    so the front waves, which start first on the narrow part of the course,
    are the smaller ones.
    """
    base, extra = divmod(runner_count, wave_count)
    return [base] * (wave_count - extra) + [base + 1] * extra
