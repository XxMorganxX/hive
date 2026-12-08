from datetime import datetime, time, timedelta


def timesheet_by_day(sessions: list[list[str]]) -> list[str]:
    fmt = "%Y-%m-%d %H:%M"
    spans = sorted((datetime.strptime(s, fmt), datetime.strptime(e, fmt)) for s, e in sessions)
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    minutes = {}
    for start, end in merged:
        cur = start
        while cur < end:
            midnight = datetime.combine(cur.date() + timedelta(days=1), time())
            nxt = min(end, midnight)
            minutes[cur.date()] = minutes.get(cur.date(), 0) + (nxt - cur) // timedelta(minutes=1)
            cur = nxt
    lines = []
    for day in sorted(minutes):
        total = minutes[day]
        rounded = total // 15 * 15 + (15 if total % 15 >= 8 else 0)
        line = f"{day.isoformat()} {rounded // 60}:{rounded % 60:02d}"
        if rounded > 480:
            extra = rounded - 480
            line += f" +{extra // 60}:{extra % 60:02d}"
        lines.append(line)
    return lines
