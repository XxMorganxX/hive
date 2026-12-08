import calendar
from datetime import date, timedelta


def billing_cycle_slices(anchor: str, start: str, end: str) -> list[list]:
    """Split a date window into billing-cycle slices for a monthly anniversary anchor."""
    a = date.fromisoformat(anchor)
    lo = date.fromisoformat(start)
    hi = date.fromisoformat(end)
    anchor_is_month_end = a.day == calendar.monthrange(a.year, a.month)[1]

    def boundary(k: int) -> date:
        index = a.year * 12 + (a.month - 1) + k
        year, month = divmod(index, 12)
        month += 1
        last = calendar.monthrange(year, month)[1]
        return date(year, month, last if anchor_is_month_end else min(a.day, last))

    k = (lo.year * 12 + lo.month) - (a.year * 12 + a.month) + 1
    while boundary(k) > lo:
        k -= 1
    result = []
    while boundary(k) <= hi:
        cycle_first = boundary(k)
        cycle_last = boundary(k + 1) - timedelta(days=1)
        first = max(cycle_first, lo)
        last = min(cycle_last, hi)
        result.append([first.isoformat(), last.isoformat(), (last - first).days + 1,
                       (cycle_last - cycle_first).days + 1])
        k += 1
    return result
