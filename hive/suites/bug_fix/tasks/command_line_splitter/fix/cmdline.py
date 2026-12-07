"""Splitting the command lines users save in the job runner into argument lists.

Saved commands are written the way people type them in a POSIX shell, so they are split
with the shell's quoting rules (POSIX.1, Shell Command Language, section 2.2), limited
to the forms below. There is no variable expansion, globbing or comment syntax.
"""

import re

# One piece of a command line: a quoted string, a run of unquoted characters, or a run
# of unquoted whitespace. Whitespace means space, tab, carriage return and line feed.
_PIECE = re.compile(
    r"""
      '(?P<single>[^']*)'                   # single quotes: everything inside is literal
    | "(?P<double>(?:\\.|[^"\\])*)"         # double quotes: \" and \\ are escapes
    | (?P<bare>(?:\\.|[^ \t\r\n'"\\])+)     # unquoted: a backslash escapes the next character
    | (?P<space>[ \t\r\n]+)
    """,
    re.VERBOSE | re.DOTALL,
)


def _piece_text(match: re.Match) -> str:
    """The characters a quoted or unquoted piece stands for, with its quoting removed."""
    if match.group("single") is not None:
        return match.group("single")
    if match.group("double") is not None:
        # Inside double quotes a backslash only escapes " and \; any other is kept.
        return re.sub(r'\\(["\\])', r"\1", match.group("double"))
    return re.sub(r"\\(.)", r"\1", match.group("bare"), flags=re.DOTALL)


def split_command(line: str) -> list[str]:
    """Split a command line into its arguments.

    - Unquoted whitespace separates arguments. A run of it counts once, and whitespace
      at the start or end of the line is ignored.
    - In single quotes every character is literal, up to the next single quote.
    - In double quotes every character is literal, except that \\" stands for " and \\\\
      for \\. Any other backslash is kept as it is.
    - Outside quotes a backslash makes the next character literal, whitespace and quotes
      included.
    - Quoted and unquoted pieces with no unquoted whitespace between them form a single
      argument: a"b c"'d' is the one argument "ab cd".
    - A pair of quotes with nothing inside still makes an argument, so '' alone is an
      empty argument.

    Raises ValueError for an unterminated quote or a backslash at the very end.
    """
    arguments = []
    # The argument being built, or None between arguments. "" is a real (empty) argument,
    # so None is what marks that no piece has been read since the last whitespace.
    current = None
    position = 0
    while position < len(line):
        match = _PIECE.match(line, position)
        if match is None:
            raise ValueError(f"unterminated quote or trailing backslash at offset {position}")
        position = match.end()
        if match.group("space") is not None:
            if current is not None:
                arguments.append(current)
                current = None
            continue
        current = (current or "") + _piece_text(match)
    if current is not None:
        arguments.append(current)
    return arguments
