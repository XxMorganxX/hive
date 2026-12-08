import copy

GROUP_ORDER = {"~": 0, "=": 1, "+": 2, "-": 3}


def merge_with_directives(base: dict, override: dict) -> dict:
    """Merge override into base, honouring the key suffixes ~ (delete), = (replace whole), + (append), - (remove)."""
    result = copy.deepcopy(base)
    entries = []
    for key, value in override.items():
        marker = key[-1] if key[-1] in GROUP_ORDER else ""
        name = key[:-1] if marker else key
        entries.append((GROUP_ORDER.get(marker, 1), marker, name, value))
    for _, marker, name, value in sorted(entries, key=lambda entry: entry[0]):
        if marker == "~":
            result.pop(name, None)
        elif marker == "=":
            result[name] = copy.deepcopy(value)
        elif marker == "+":
            result[name] = result.get(name, []) + copy.deepcopy(value)
        elif marker == "-":
            if name in result:
                result[name] = [item for item in result[name] if item not in value]
        elif isinstance(value, dict):
            current = result.get(name)
            result[name] = merge_with_directives(current if isinstance(current, dict) else {}, value)
        else:
            result[name] = copy.deepcopy(value)
    return result
