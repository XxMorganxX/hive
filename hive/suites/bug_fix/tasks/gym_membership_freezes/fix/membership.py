"""End dates for gym memberships that members can freeze."""

from datetime import date, timedelta

from periods import merge_periods, parse_period


def membership_end(start: str, term_days: int, freezes: list[list[str]]) -> dict:
    """When a membership ends, once its freezes are taken into account.

    A membership bought on `start` (an ISO date) gives `term_days` days of use, counting `start`
    as the first; with no freezes it ends on start + term_days - 1. While a membership is frozen
    its days are not used up, so every frozen day moves the end date one day later.

    `freezes` holds [first, last] for each freeze the member asked for, as ISO dates with both
    days included. Members add freezes whenever they like, so the list may be in any order, and
    freezes may overlap or touch each other; a day covered by more than one freeze is still only
    one frozen day. Frozen days before `start` do not count. A freeze only counts for days that
    fall on or before the end date, and that end date already includes the days added by every
    earlier freeze, so a freeze that starts after the original end can still count once earlier
    freezes have moved the end past its first day. In other words, the membership ends on the
    day its `term_days`-th unfrozen day falls, counting from `start`.

    Returns {"end": ISO date of the last day of the membership, "frozen_days": the number of
    frozen days from `start` to that end date}.
    """
    if term_days < 1:
        raise ValueError("a membership lasts at least one day")
    first_day = date.fromisoformat(start)
    end = first_day + timedelta(days=term_days - 1)
    frozen_days = 0

    periods = merge_periods(sorted(parse_period(first, last) for first, last in freezes))
    for first, last in periods:
        if last < first_day:
            continue
        first = max(first, first_day)
        if first > end:
            break  # the periods are in date order, so no later one can start before the end
        days = (last - first).days + 1
        end += timedelta(days=days)
        frozen_days += days

    return {"end": end.isoformat(), "frozen_days": frozen_days}
