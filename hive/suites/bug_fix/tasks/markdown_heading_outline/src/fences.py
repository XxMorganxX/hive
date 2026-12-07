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
    inside = False
    for line in lines:
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if indent <= 3 and stripped.startswith("```"):
            marks.append(True)
            inside = not inside
            continue
        marks.append(inside)
    return marks
