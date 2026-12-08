"""Finds the inline Markdown links on a wiki page, for the page's link panel."""


def _close_text(markdown: str, start: int) -> int | None:
    """Index of the "]" closing the link text opened by the "[" at `start`, or None."""
    depth = 0
    for index in range(start, len(markdown)):
        char = markdown[index]
        if char == "\n":
            return None
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return index
    return None


def _close_destination(markdown: str, start: int) -> int | None:
    """Index of the ")" closing the destination opened by the "(" at `start`, or None."""
    depth = 0
    for index in range(start, len(markdown)):
        char = markdown[index]
        if char.isspace():
            return None
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def extract_links(markdown: str) -> list[list[str]]:
    """Every inline link in `markdown`, in order, as [link text, destination].

    An inline link is "[", the link text, "]", then immediately "(", the destination and ")":

    - The link text may contain "[" and "]" as long as they balance; it never contains a
      newline. It may be empty.
    - The destination contains no whitespace. It may contain "(" and ")" as long as they
      balance, and it may be empty.
    - An image, "!" immediately followed by something of the link form, is not a link and is
      skipped whole.
    - Backslashes have no special meaning.

    The page is scanned left to right. After a link (or image) the scan carries on after its
    closing ")". A "[" that does not start a link is ordinary text, and the scan carries on
    with the character after it, so "[see [a](b)" holds the link ["a", "b"].
    """
    links = []
    index = 0
    while index < len(markdown):
        if markdown[index] != "[":
            index += 1
            continue
        text_end = _close_text(markdown, index)
        if text_end is None or markdown[text_end + 1:text_end + 2] != "(":
            index += 1
            continue
        destination_end = _close_destination(markdown, text_end + 1)
        if destination_end is None:
            index += 1
            continue
        if not (index > 0 and markdown[index - 1] == "!"):
            links.append([markdown[index + 1:text_end], markdown[text_end + 2:destination_end]])
        index = destination_end + 1
    return links
