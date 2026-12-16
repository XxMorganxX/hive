"""Start-wave plan for the city marathon."""

from seeding import seed_order, wave_sizes

WAVE_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _clock(minutes_after_midnight: int) -> str:
    return f"{minutes_after_midnight // 60:02d}:{minutes_after_midnight % 60:02d}"


def plan_waves(runners: list[dict], wave_count: int, first_start: str, interval_minutes: int) -> list[dict]:
    """Put every runner in a start wave.

    runners:          dicts with "bib" (int), "registered" (int, the registration
                      number; unique) and "predicted" (the predicted finish
                      "H:MM:SS", or None).
    wave_count:       how many waves, at least 1 and at most the number of runners.
    first_start:      the first wave's start time, "HH:MM".
    interval_minutes: the gap between one wave's start and the next.

    Runners are seeded fastest first (see seeding.seed_order) and dealt into the
    waves in that order: the fastest runners fill wave A, the next wave B, and so
    on, with the wave sizes from seeding.wave_sizes. Waves are labelled "A", "B", ...
    and wave i (counting from 0) starts i * interval_minutes after first_start.

    Returns one dict per wave, first wave first:
    {"wave": label, "start": "HH:MM", "bibs": the wave's bibs in seed order}.
    """
    if not 1 <= wave_count <= min(len(runners), len(WAVE_LABELS)):
        raise ValueError("wave_count must be between 1 and the number of runners")
    hours, minutes = (int(part) for part in first_start.split(":"))
    start = hours * 60 + minutes
    seeded = seed_order(runners)
    plan = []
    taken = 0
    for index, size in enumerate(wave_sizes(len(seeded), wave_count)):
        plan.append(
            {
                "wave": WAVE_LABELS[index],
                "start": _clock(start + index * interval_minutes),
                "bibs": [runner["bib"] for runner in seeded[taken : taken + size]],
            }
        )
        taken += size
    return plan
