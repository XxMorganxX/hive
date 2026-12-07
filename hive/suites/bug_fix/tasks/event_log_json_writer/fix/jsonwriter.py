"""Writing the JSON text of event log lines.

Output is ASCII-only, compact JSON (RFC 8259): byte for byte what
json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False) gives.
"""

# The two-character escapes JSON defines for these characters (RFC 8259, section 7).
_SHORT_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _escape_character(character: str) -> str:
    if character in _SHORT_ESCAPES:
        return _SHORT_ESCAPES[character]
    if " " <= character <= "~":
        return character
    # Everything else, control characters and non-ASCII alike, is written as \uXXXX
    # with lowercase hex digits. \u takes exactly four digits, so a character above
    # U+FFFF is written as its UTF-16 surrogate pair (RFC 8259, section 7).
    code = ord(character)
    if code > 0xFFFF:
        code -= 0x10000
        return f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}"
    return f"\\u{code:04x}"


def encode_string(text: str) -> str:
    return '"' + "".join(_escape_character(character) for character in text) + '"'


def encode(value) -> str:
    """Encode None, booleans, ints, finite floats, strings, lists, tuples and dicts.

    Dict keys must be strings and keep their insertion order. Raises TypeError for any
    other type, and ValueError for NaN or an infinite float.
    """
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(int(value))
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(f"cannot encode {value!r} as JSON")
        return repr(value)
    if isinstance(value, str):
        return encode_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(encode(item) for item in value) + "]"
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"dict keys must be strings, not {type(key).__name__}")
            parts.append(encode_string(key) + ":" + encode(item))
        return "{" + ",".join(parts) + "}"
    raise TypeError(f"cannot encode {type(value).__name__} as JSON")
