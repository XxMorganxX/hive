MONTH_LENGTHS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def day_of_year(date: str) -> int:
    year, month, day = (int(part) for part in date.split("-"))
    days_before = sum(MONTH_LENGTHS[: month - 1])
    if month > 2 and is_leap(year):
        days_before += 1
    return days_before + day
