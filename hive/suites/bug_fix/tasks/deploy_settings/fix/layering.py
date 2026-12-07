"""Laying one settings mapping over another."""

import copy


def merge(base: dict, override: dict) -> dict:
    """`override` laid over `base`, as a new mapping.

    Neither input is changed, and the result shares nothing mutable with them: later
    changes to the result, at any depth, never reach `base` or `override`.

    - A dict in the override that meets a dict in the base is merged into it, key by key.
    - A list in the override that meets a list in the base is appended to it: the
      base's items first, then the override's.
    - A key the override maps to None is removed.
    - Any other override value replaces the base's value.
    """
    result = copy.deepcopy(base)
    for key, value in override.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        elif isinstance(value, list) and isinstance(result.get(key), list):
            result[key] += copy.deepcopy(value)
        else:
            result[key] = copy.deepcopy(value)
    return result
