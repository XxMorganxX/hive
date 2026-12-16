"""What a stay in the station car park costs."""

from datetime import datetime, timedelta

from tariff import DAILY_MAXIMUM_PENCE, GRACE_MINUTES, HOURLY_PENCE, format_pence

ONE_HOUR = timedelta(hours=1)


def parse_time(text: str) -> datetime:
    """A barrier time written "YYYY-MM-DD HH:MM", in the car park's local time.

    The barrier clock does not change for summer time, so every day has 24 hours.
    """
    return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")


def parking_charge(entry: str, exit: str) -> dict:
    """The charge for one stay, from the entry and exit barrier times.

    The tariff (see tariff.py):

    - A stay of GRACE_MINUTES or less is free. The grace period is not taken off longer stays:
      they are charged from the moment of entry.
    - Otherwise the stay is cut into one-hour blocks counted from the entry time: the first
      block starts at entry, the next one hour later, and so on. Every block that starts before
      the exit time is charged in full at HOURLY_PENCE, so a started hour costs a whole hour.
    - The daily maximum applies to each calendar day separately. Each block belongs to the
      calendar day on which it starts, even if it ends after midnight, and the blocks belonging
      to one day cost at most DAILY_MAXIMUM_PENCE together.

    Returns {"blocks": the number of charged blocks, "total_pence": the charge in pence,
    "receipt": the charge written by tariff.format_pence}.
    """
    arrived, left = parse_time(entry), parse_time(exit)
    if left < arrived:
        raise ValueError(f"exit {exit} is before entry {entry}")
    if left - arrived <= timedelta(minutes=GRACE_MINUTES):
        return {"blocks": 0, "total_pence": 0, "receipt": format_pence(0)}

    blocks_per_day: dict = {}
    block_start = arrived
    while block_start < left:
        day = block_start.date()
        blocks_per_day[day] = blocks_per_day.get(day, 0) + 1
        block_start += ONE_HOUR

    blocks = sum(blocks_per_day.values())
    total = sum(min(count * HOURLY_PENCE, DAILY_MAXIMUM_PENCE) for count in blocks_per_day.values())
    return {"blocks": blocks, "total_pence": total, "receipt": format_pence(total)}
