"""Building shareable links to catalogue searches."""

from percent import percent_encode


def _value_text(value) -> str:
    # Booleans first: bool is a subclass of int, and str(True) would give "True".
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _pairs(params: dict) -> list[tuple[str, str]]:
    pairs = []
    for name, value in params.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            pairs.extend((name, _value_text(item)) for item in value if item is not None)
        else:
            pairs.append((name, _value_text(value)))
    return pairs


def build_search_link(base_url: str, params: dict) -> str:
    """Return base_url with params appended as a query string.

    params maps each query name to a value:
    - a string or a number is written as str(value); True and False as "true" and "false";
    - a list or tuple repeats the name once per item, in order, as in "tag=a&tag=b";
    - None (as a value or as a list item) is left out.
    Pairs keep the order of params. Every name and value is percent-encoded (see
    percent.percent_encode) and pairs are joined as "name=value" with "&". The query is
    appended after "?", or after "&" if base_url already contains a "?". If no pairs
    remain, base_url is returned unchanged.
    """
    pairs = _pairs(params)
    if not pairs:
        return base_url
    query = "&".join(f"{percent_encode(name)}={percent_encode(value)}" for name, value in pairs)
    separator = "&" if "?" in base_url else "?"
    return f"{base_url}{separator}{query}"
