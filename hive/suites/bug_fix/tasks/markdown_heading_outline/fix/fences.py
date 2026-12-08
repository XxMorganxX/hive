"""Where the fenced code blocks of a Markdown page are."""


def code_lines(lines: list[str]) -> list[bool]:
    """For each line, whether it belongs to a fenced code block (fence lines included).

    Fences follow CommonMark (section 4.5). An opening fence is a line indented by at most
    three spaces, then at least three backticks (`) or at least three tildes (~), optionally
    followed by an info string such as "python". The block runs until a closing fence: a line
    indented by at most three spaces holding only a run of the SAME character, at least as long
    as the opening run, and nothing after it but spaces. Any other line, including a shorter
    fence, a fence of the other character, or a fence followed by an info string, is part of
    the block's content. A block that is never closed runs to the end of the page.
    """
    marks = []
    open_fence = None  # (character, run length) of the block we are in, or None
    for line in lines:
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if open_fence is None:
            fence = _fence_run(stripped) if indent <= 3 else None
            if fence is not None:
                open_fence = fence
            marks.append(fence is not None)
            continue
        marks.append(True)
        character, length = open_fence
        run = _fence_run(stripped) if indent <= 3 else None
        if run is not None and run[0] == character and run[1] >= length and stripped[run[1]:].strip(" ") == "":
            open_fence = None
    return marks


def _fence_run(stripped: str) -> tuple[str, int] | None:
    """(character, length) of the fence run a line starts with, or None if it starts none."""
    for character in "`~":
        length = len(stripped) - len(stripped.lstrip(character))
        if length >= 3:
            return character, length
    return None
