"""Peak vibration per window of consecutive readings, with alarms."""

from rolling import RollingMax


def peak_report(readings: list[float], window: int, alarm_level: float) -> dict:
    """Peaks over every window of `window` consecutive readings.

    readings:    vibration readings in the order they were taken.
    window:      number of consecutive readings per window, at least 1.
    alarm_level: a window raises an alarm when its peak is >= alarm_level.

    The windows start at reading 0, 1, 2, ... and there is one for every start that
    leaves `window` readings, so there are len(readings) - window + 1 of them (none
    when there are fewer readings than `window`).

    Returns:
        {
            "peaks": the largest reading in each window, in order of the window's start,
            "alarms": start indexes of the windows that raise an alarm, ascending,
        }
    """
    tracker = RollingMax(window)
    peaks = []
    for position, reading in enumerate(readings):
        tracker.push(position, reading)
        if position >= window - 1:
            peaks.append(tracker.maximum())
    alarms = [start for start, peak in enumerate(peaks) if peak >= alarm_level]
    return {"peaks": peaks, "alarms": alarms}
