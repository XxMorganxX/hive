def _minutes(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)  # "24:00" is 1440, the end of the day


def _clock(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def room_occupancy_timeline(bookings: list[list[str]]) -> list[str]:
    spans = [(name, _minutes(start), _minutes(end)) for name, start, end in bookings]
    cuts = sorted({minute for _, start, end in spans for minute in (start, end)})
    stretches: list[list] = []  # [start, end, names]
    for left, right in zip(cuts, cuts[1:]):
        present = sorted({name for name, start, end in spans if start <= left and right <= end})
        if not present:
            continue
        if stretches and stretches[-1][1] == left and stretches[-1][2] == present:
            stretches[-1][1] = right  # a boundary that leaves the same people present does not split
        else:
            stretches.append([left, right, present])
    return [f"{_clock(start)}-{_clock(end)} {'+'.join(names)}" for start, end, names in stretches]
