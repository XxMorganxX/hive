def expand_number_ranges(spec: str) -> list[int]:
    numbers: set[int] = set()
    for raw_item in spec.split(","):
        item = raw_item.strip()
        if not item:
            continue
        if "-" not in item:
            numbers.add(int(item))
            continue
        bounds, _, step_text = item.partition("/")
        start_text, end_text = bounds.split("-")
        start, end = int(start_text), int(end_text)
        step = int(step_text) if step_text else 1
        direction = 1 if end >= start else -1
        numbers.update(range(start, end + direction, step * direction))
    return sorted(numbers)
