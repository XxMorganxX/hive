import re

_STEP = re.compile(r"\.\.([A-Za-z_][A-Za-z0-9_]*|\*)|\.([A-Za-z_][A-Za-z0-9_]*|\*)|\[(-?\d+)\]")
_PLAIN_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _children(path: str, value):
    if isinstance(value, dict):
        for key, child in value.items():
            if _PLAIN_KEY.fullmatch(key):
                yield path + "." + key, child
            else:
                quoted = key.replace("\\", "\\\\").replace('"', '\\"')
                yield path + '["' + quoted + '"]', child
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield f"{path}[{index}]", child


def _descendants(path: str, value):
    for child_path, child in _children(path, value):
        yield child_path, child
        yield from _descendants(child_path, child)


def select_json_paths(data, pattern: str) -> list[list]:
    nodes = [("$", data)]
    for match in _STEP.finditer(pattern, 1):
        deep, child, index = match.groups()
        selected = []
        for path, value in nodes:
            if index is not None:
                if isinstance(value, list) and -len(value) <= int(index) < len(value):
                    position = int(index) % len(value)
                    selected.append((f"{path}[{position}]", value[position]))
            elif child == "*":
                selected.extend(_children(path, value))
            elif child is not None:
                if isinstance(value, dict) and child in value:
                    selected.extend(_children(path, {child: value[child]}))
            elif deep == "*":
                selected.extend(_descendants(path, value))
            else:
                for p, v in [(path, value), *_descendants(path, value)]:
                    if isinstance(v, dict) and deep in v:
                        selected.extend(_children(p, {deep: v[deep]}))
        seen = set()
        nodes = [(p, v) for p, v in selected if not (p in seen or seen.add(p))]
    return [[path, value] for path, value in nodes]
