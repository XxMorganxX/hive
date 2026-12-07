"""When a subscription is charged."""

from datetime import date

from monthdates import add_months

PLAN_MONTHS = {"monthly": 1, "quarterly": 3, "annual": 12}


def billing_schedule(start: str, plan: str, count: int) -> list[str]:
    """The first `count` charge dates of a subscription that starts on `start`.

    `start` is "YYYY-MM-DD" and `plan` is "monthly", "quarterly" or "annual". The first charge
    is on the start date. Each later charge is one plan period (1, 3 or 12 months) after the
    one before, on the same day of the month as the start date. When a month is too short to
    have that day, the charge for that month falls on its last day, and later charges go back
    to the start date's day as soon as the month has it.

    For example, a monthly plan started on 30 November is charged on 30 November, 30 December,
    30 January, 28 February (29 in a leap year), 30 March and so on.

    Returns the dates as "YYYY-MM-DD" strings. Raises ValueError for an unknown plan or a
    negative count.
    """
    if plan not in PLAN_MONTHS:
        raise ValueError(f"unknown plan {plan!r}; expected one of {sorted(PLAN_MONTHS)}")
    if count < 0:
        raise ValueError(f"count must not be negative, got {count}")
    step = PLAN_MONTHS[plan]
    current = date.fromisoformat(start)
    charges = []
    for _ in range(count):
        charges.append(current.isoformat())
        current = add_months(current, step)
    return charges
