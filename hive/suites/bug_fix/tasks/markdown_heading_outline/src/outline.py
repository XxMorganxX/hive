"""The "On this page" outline shown beside every page of the documentation site."""

from anchors import AnchorNamer
from fences import code_lines


def table_of_contents(markdown: str) -> list[dict]:
    """The headings of a Markdown page, in page order, for the outline sidebar.

    Only ATX headings count (CommonMark section 4.2): a line indented by at most three spaces,
    then 1 to 6 "#" characters, then a space or the end of the line. The level is the number
    of "#" characters. The title is the rest of the line with surrounding spaces removed and
    with an optional closing run of "#" characters taken off when a space comes before it
    ("## Setup ##" has the title "Setup").

    Lines inside fenced code blocks are code, not headings, however much they look like one:
    see fences.code_lines for where code blocks start and end.

    Each heading is {"level": 1-6, "title": its title, "anchor": its link anchor}, with
    anchors given out in page order as anchors.AnchorNamer describes.
    """
    lines = markdown.split("\n")
    in_code = code_lines(lines)
    namer = AnchorNamer()
    outline = []
    for line, is_code in zip(lines, in_code):
        if is_code:
            continue
        heading = _atx_heading(line)
        if heading is None:
            continue
        level, title = heading
        outline.append({"level": level, "title": title, "anchor": namer.anchor_for(title)})
    return outline


def _atx_heading(line: str) -> tuple[int, str] | None:
    """(level, title) when the line is an ATX heading, otherwise None."""
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return None
    level = len(stripped) - len(stripped.lstrip("#"))
    if not 1 <= level <= 6:
        return None
    rest = stripped[level:]
    if rest and rest[0] != " ":
        return None
    title = rest.strip(" ")
    closing = title.rstrip("#")
    if closing != title and (closing == "" or closing.endswith(" ")):
        title = closing.strip(" ")
    return level, title
