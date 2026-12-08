"""The filters a template placeholder can use.

A filter is written after a `|` in a placeholder, with any argument after a colon:
`{{ title | truncate:30 }}`. Each filter takes the placeholder's text and returns new text.

- upper: every letter in upper case.
- lower: every letter in lower case.
- trim: leading and trailing whitespace removed.
- truncate:N: text longer than N characters is cut to its first N characters, any whitespace
  at the end of those is removed, and "..." is added. Text of N characters or fewer is unchanged.
- default:TEXT: empty text is replaced by TEXT, everything after the colon exactly as written in
  the template. Other text is unchanged.
- safe: marks the text as trusted HTML, written by our own staff, so that it goes into the
  email exactly as it is, without escaping. It doesn't change the text.
"""

import html


def _upper(text: str, argument: str) -> str:
    return text.upper()


def _lower(text: str, argument: str) -> str:
    return text.lower()


def _trim(text: str, argument: str) -> str:
    return text.strip()


def _truncate(text: str, argument: str) -> str:
    limit = int(argument)
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _default(text: str, argument: str) -> str:
    return text if text else argument


def _safe(text: str, argument: str) -> str:
    return html.unescape(text)


FILTERS = {
    "upper": _upper,
    "lower": _lower,
    "trim": _trim,
    "truncate": _truncate,
    "default": _default,
    "safe": _safe,
}


def apply_filter(text: str, spec: str) -> str:
    """Apply the filter written as `spec` ("truncate:30", "upper", ...) to `text`."""
    name, _, argument = spec.partition(":")
    name = name.strip()
    if name not in FILTERS:
        raise ValueError(f"unknown filter: {name!r}")
    return FILTERS[name](text, argument)
