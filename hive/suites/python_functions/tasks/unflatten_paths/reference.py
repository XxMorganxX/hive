def _segments(path: str) -> list:
    """Split a path into str keys and int indexes, undoing backslash escapes inside keys."""
    segments, key, i = [], "", 0
    while i < len(path):
        char = path[i]
        if char == "\\":
            key += path[i + 1]
            i += 2
            continue
        if char in ".[":
            if key:
                segments.append(key)
                key = ""
            if char == "[":
                close = path.index("]", i)
                segments.append(int(path[i + 1:close]))
                i = close
        else:
            key += char
        i += 1
    if key:
        segments.append(key)
    return segments


def _slot(container, segment, empty):
    """Return container[segment], first creating it as `empty` (and growing a list) when it is unset."""
    if isinstance(segment, int):
        container.extend([None] * (segment + 1 - len(container)))
        if container[segment] is None:
            container[segment] = empty
    elif segment not in container:
        container[segment] = empty
    return container[segment]


def unflatten_paths(flat: dict) -> dict:
    """Build nested dicts and lists from a flat dict whose keys are escaped dotted paths with [n] indexes."""
    root = {}
    for path, value in flat.items():
        segments = _segments(path)
        container = root
        for segment, following in zip(segments, segments[1:]):
            container = _slot(container, segment, [] if isinstance(following, int) else {})
        last = segments[-1]
        if isinstance(last, int):
            container.extend([None] * (last + 1 - len(container)))
        container[last] = value
    return root
