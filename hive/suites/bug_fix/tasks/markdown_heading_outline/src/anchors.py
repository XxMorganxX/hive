"""Link anchors for headings, the way the documentation site's renderer makes them."""


class AnchorNamer:
    """Gives each heading of one page its anchor.

    The anchor of a title is the title in lower case, with every character removed that is
    not a letter, a digit, a space, a hyphen or an underscore, and then each space replaced by
    a hyphen ("Install & Run" gives "install--run"). The first heading with a given anchor
    keeps it; later ones get "-1", "-2", ... appended, counting how many earlier headings on
    the page had that same anchor.
    """

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def anchor_for(self, title: str) -> str:
        base = "".join(ch for ch in title.lower() if ch.isalnum() or ch in " -_").replace(" ", "-")
        count = self._seen.get(base, 0)
        self._seen[base] = count + 1
        return base if count == 0 else f"{base}-{count}"
