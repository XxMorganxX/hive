"""Positions in source text: from a character offset to a line and column, and back to the line.

Line terminators are the ones Python itself accepts in source files (The Python Language
Reference, "Lexical analysis", section "Physical lines"): a line feed (LF, "\n"), a carriage
return followed by a line feed (CR LF, "\r\n", which is one terminator, not two), or a carriage
return on its own (CR, "\r"). Files saved on Unix, on Windows and on classic Mac OS use one
each, and a file edited on several systems can mix them. No other character ends a line: a form
feed, a vertical tab or a Unicode line separator is ordinary text.
"""

from bisect import bisect_right

LINE_FEED = "\n"


def line_starts(text: str) -> list[int]:
    """The offset at which each line of `text` starts, in order.

    The first line starts at offset 0 and every other line right after a line terminator. So
    text that ends with a terminator ends with an empty line, and empty text is one empty line.
    """
    starts = [0]
    for offset, character in enumerate(text):
        if character == LINE_FEED:
            starts.append(offset + 1)
    return starts


def line_and_column(starts: list[int], offset: int) -> tuple[int, int]:
    """The 1-based line and column of `offset`, given the line_starts of the text.

    The column counts characters from the start of the line, the first character being column
    1. An offset that points at a line terminator belongs to the line the terminator ends, and
    the end of the text (offset len(text)) belongs to the last line.
    """
    line_index = bisect_right(starts, offset) - 1
    return line_index + 1, offset - starts[line_index] + 1


def line_text(text: str, starts: list[int], line: int) -> str:
    """The text of the 1-based `line`, given the line_starts of the text, without its terminator."""
    start = starts[line - 1]
    end = starts[line] if line < len(starts) else len(text)
    return text[start:end].removesuffix(LINE_FEED)
