"""Binary searches over a list sorted in ascending order (duplicates allowed)."""


def first_index_at_least(values: list[float], target: float) -> int:
    """Index of the first value >= target, or len(values) if there is none."""
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] <= target:
            low = middle + 1
        else:
            high = middle
    return low


def first_index_above(values: list[float], target: float) -> int:
    """Index of the first value > target, or len(values) if there is none."""
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] <= target:
            low = middle + 1
        else:
            high = middle
    return low


def count_between(values: list[float], low: float, high: float) -> int:
    """How many values v satisfy low <= v <= high."""
    if high < low:
        return 0
    return first_index_above(values, high) - first_index_at_least(values, low)
