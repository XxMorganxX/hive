FIELDS = [(0, 59, None), (0, 23, None), (1, 31, None), (1, 12, "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC"), (0, 7, "SUN MON TUE WED THU FRI SAT")]


def expand_cron_fields(expression: str) -> list[list[int]]:
    """Expand the five fields of a cron expression into sorted lists of the values each field names."""
    result = []
    for text, (low, high, names) in zip(expression.split(), FIELDS):
        first_name_value = 1 if names and names.startswith("JAN") else 0
        lookup = {name: index + first_name_value for index, name in enumerate(names.split())} if names else {}

        def value(token: str) -> int:
            return lookup[token.upper()] if token.upper() in lookup else int(token)

        chosen = set()
        for item in text.split(","):
            range_part, _, step_text = item.partition("/")
            step = int(step_text) if step_text else 1
            if range_part == "*":
                start, end = low, high
            elif "-" in range_part:
                start_text, end_text = range_part.split("-")
                start, end = value(start_text), value(end_text)
            else:
                start = value(range_part)
                end = high if step_text else start
            if start <= end:
                sequence = list(range(start, end + 1))
            else:
                sequence = list(range(start, high + 1)) + list(range(low, end + 1))
            chosen.update(sequence[::step])
        if high == 7:
            chosen = {0 if v == 7 else v for v in chosen}
        result.append(sorted(chosen))
    return result
