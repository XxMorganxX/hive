"""Days of the week as the opening-hours notation writes them."""

DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]


def parse_days(selector: str) -> list[str]:
    """The days named by a day selector, each once, in week order (Monday first).

    A selector is a comma-separated list of single days ("Sa") and day ranges ("Mo-Fr").
    A range runs forwards through the week and may wrap past Sunday: "Fr-Mo" is Friday,
    Saturday, Sunday and Monday. Raises ValueError on an unknown day.
    """
    named = set()
    for part in selector.split(","):
        first, _, last = part.strip().partition("-")
        start = DAYS.index(first)
        end = DAYS.index(last) if last else start
        length = (end - start) % len(DAYS) + 1
        for offset in range(length):
            named.add(DAYS[(start + offset) % len(DAYS)])
    return [day for day in DAYS if day in named]
