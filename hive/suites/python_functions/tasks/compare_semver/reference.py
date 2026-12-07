def _parse(version: str) -> tuple[tuple[int, int, int], list[str] | None]:
    version = version.split("+", 1)[0]
    core, has_prerelease, prerelease = version.partition("-")
    major, minor, patch = (int(part) for part in core.split("."))
    return (major, minor, patch), prerelease.split(".") if has_prerelease else None


def _identifier_key(identifier: str) -> tuple[int, int, str]:
    # Numeric identifiers sort before every non-numeric one.
    return (0, int(identifier), "") if identifier.isdigit() else (1, 0, identifier)


def _sign(left: object, right: object) -> int:
    return (left > right) - (left < right)


def compare_semver(a: str, b: str) -> int:
    core_a, pre_a = _parse(a)
    core_b, pre_b = _parse(b)
    if core_a != core_b:
        return _sign(core_a, core_b)
    if pre_a is None or pre_b is None:
        return _sign(pre_a is None, pre_b is None)
    for left, right in zip(pre_a, pre_b):
        if left != right:
            return _sign(_identifier_key(left), _identifier_key(right))
    return _sign(len(pre_a), len(pre_b))
