"""Clock times as printed in the timetable."""


def parse_clock(text):
    """Minutes for an 'H:MM' or 'HH:MM' time; hours may run past 23.

    Following the GTFS convention, a service that runs past midnight may
    print '24:10' or '25:05', which mean 1450 and 1505 minutes.
    """
    hours, minutes = text.strip().split(":")
    if len(minutes) != 2 or not hours.isdigit() or not minutes.isdigit():
        raise ValueError(f"bad time: {text!r}")
    if int(minutes) > 59:
        raise ValueError(f"bad time: {text!r}")
    return int(hours) * 60 + int(minutes)
