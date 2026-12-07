def flatten_dict(data: dict, separator: str = ".") -> dict:
    flat: dict = {}
    for key, value in data.items():
        if isinstance(value, dict) and value:
            for child_key, child_value in flatten_dict(value, separator).items():
                flat[f"{key}{separator}{child_key}"] = child_value
        else:
            flat[key] = value
    return flat
