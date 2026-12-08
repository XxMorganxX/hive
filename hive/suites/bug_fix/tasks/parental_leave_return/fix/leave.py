"""Return-to-work dates for parental leave.

A leave of ``weeks`` weeks is an entitlement of ``weeks * 5`` days of leave.
Days of leave are working days (see ``workdays``): the leave uses up one day
for each working day it covers, and weekends and observed public holidays
inside the leave use up nothing, so they make the leave run longer.

The leave begins on the first working day on or after the requested start.
The employee returns on the first working day after the last day of leave.
"""

from datetime import date, timedelta

from workdays import is_working_day, next_working_day, observed_holidays


def return_date(start, weeks, holidays=()):
    """Return the ISO date on which the employee is back at work.

    ``start`` is the requested first day of leave as an ISO date string,
    ``weeks`` a positive whole number of weeks and ``holidays`` the ISO dates
    on which public holidays fall (observed as described in ``workdays``).
    """
    observed = observed_holidays(holidays)
    day = next_working_day(date.fromisoformat(start), observed)
    remaining = weeks * 5
    while remaining:
        if is_working_day(day, observed):
            remaining -= 1
        day += timedelta(days=1)
    return next_working_day(day, observed).isoformat()
