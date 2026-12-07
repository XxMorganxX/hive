import re

STEP = re.compile(r"\.?([^.\[\]]+)|\[(-?\d+)\]")


def get_by_path(data, path: str, default=None):
    current = data
    for match in STEP.finditer(path):
        key, index = match.group(1), match.group(2)
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                return default
            current = current[key]
        else:
            position = int(index)
            if not isinstance(current, list) or not -len(current) <= position < len(current):
                return default
            current = current[position]
    return current
