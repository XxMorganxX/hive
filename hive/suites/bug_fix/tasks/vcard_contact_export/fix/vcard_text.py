r"""Property values for vCard 4.0 files (RFC 6350), as the address book exports them.

A text value may contain any character, but four characters mean something in a vCard line, so
inside a value they are escaped with a backslash (RFC 6350, section 3.4): a backslash is written
\\, a comma \, a semicolon \; and a line break \n.

Some properties (N, ORG and ADR) have structured values made of several components, written in
a fixed order and separated by semicolons. A component may hold several values, separated by
commas, or none. The separators themselves are written as they are; only the commas,
semicolons, backslashes and line breaks inside a value are escaped.
"""


def escape_text(value: str) -> str:
    """One text value with backslashes, commas, semicolons and line breaks escaped."""
    value = value.replace("\\", "\\\\")
    value = value.replace(",", "\\,").replace(";", "\;")
    return value.replace("\r\n", "\\n").replace("\n", "\\n")


def structured_value(components: list[list[str]]) -> str:
    """A structured value: each component is a list of values (an empty list for none)."""
    return ";".join(",".join(escape_text(value) for value in values) for values in components)


def content_line(name: str, value: str, parameters: str = "") -> str:
    """One property line, "NAME;PARAMETERS:value"; `value` must already be written for vCard."""
    return f"{name};{parameters}:{value}" if parameters else f"{name}:{value}"
