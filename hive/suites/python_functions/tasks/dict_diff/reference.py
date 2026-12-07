def _same(left, right) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


def _walk(old: dict, new: dict, prefix: str, changes: list[list]) -> None:
    for key in old.keys() | new.keys():
        path = f"{prefix}{key}"
        if key not in old:
            changes.append(["added", path, None, new[key]])
        elif key not in new:
            changes.append(["removed", path, old[key], None])
        elif isinstance(old[key], dict) and isinstance(new[key], dict):
            _walk(old[key], new[key], f"{path}.", changes)
        elif not _same(old[key], new[key]):
            changes.append(["changed", path, old[key], new[key]])


def dict_diff(old: dict, new: dict) -> list[list]:
    changes: list[list] = []
    _walk(old, new, "", changes)
    return sorted(changes, key=lambda change: change[1])
