import calendar


def _last_of_february(year, month, day):
    return month == 2 and day == calendar.monthrange(year, 2)[1]


def accrued_interest_30_360(principal_cents: int, rate_bp: int, start: str, end: str) -> list[int]:
    y1, m1, d1 = (int(p) for p in start.split("-"))
    y2, m2, d2 = (int(p) for p in end.split("-"))
    start_feb = _last_of_february(y1, m1, d1)
    end_feb = _last_of_february(y2, m2, d2)
    if start_feb and end_feb:
        d2 = 30
    if start_feb:
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30
    days = 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)
    numerator = principal_cents * rate_bp * days
    denominator = 10000 * 360
    interest = (2 * numerator + denominator) // (2 * denominator)
    return [days, interest]
