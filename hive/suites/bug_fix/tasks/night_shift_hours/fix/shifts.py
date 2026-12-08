"""Turn clocked shifts into the minutes payroll pays per business day.

See clock.py for what a business day is. Weekend minutes are minutes that
fall in a business day whose date is a Saturday or a Sunday, so a Friday
night shift is paid at the weekday rate until 06:00 on Saturday.
"""

from clock import business_date, parse_stamp, split_by_day


def hours_by_day(shifts):
    """Summarise shifts per worker.

    `shifts` is a list of dicts with keys "worker", "start" and "end", the
    times as 'YYYY-MM-DD HH:MM'. A shift with end <= start is ignored.

    Returns {worker: {"days": {"YYYY-MM-DD": minutes}, "weekend_minutes": n}}
    where "days" maps each business day the worker worked in to the minutes
    worked in it (days with no minutes are left out) and "weekend_minutes"
    is the total minutes worked in Saturday and Sunday business days. A
    worker whose shifts are all ignored is left out.
    """
    summary = {}
    for shift in shifts:
        start = parse_stamp(shift["start"])
        end = parse_stamp(shift["end"])
        if end <= start:
            continue
        record = summary.setdefault(shift["worker"], {"days": {}, "weekend_minutes": 0})
        for piece_start, piece_end in split_by_day(start, end):
            minutes = int((piece_end - piece_start).total_seconds() // 60)
            day = business_date(piece_start)
            key = day.isoformat()
            record["days"][key] = record["days"].get(key, 0) + minutes
            if day.weekday() >= 5:
                record["weekend_minutes"] += minutes
    for record in summary.values():
        record["days"] = dict(sorted(record["days"].items()))
    return summary
