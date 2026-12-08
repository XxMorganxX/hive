"""Finds the inline Markdown links on a wiki page, for the page's link panel."""

import re

# [text](destination): text without brackets, destination without whitespace or parentheses.
_LINK = re.compile(r"(!?)\[([^\[\]\n]*)\]\(([^()\s]*)\)")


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
    for match in _LINK.finditer(markdown):
        bang, text, destination = match.groups()
        if not bang:
            links.append([text, destination])
    return links
