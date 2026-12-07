"""The row of page links under a forum thread."""

GAP = "..."
DEFAULT_RADIUS = 2


def _validate(current: int, total_pages: int, radius: int) -> None:
    if total_pages < 1:
        raise ValueError("a thread has at least one page")
    if not 1 <= current <= total_pages:
        raise ValueError(f"page {current} is not between 1 and {total_pages}")
    if radius < 0:
        raise ValueError("radius must not be negative")


def _shown_pages(current: int, total_pages: int, radius: int) -> list[int]:
    """The page numbers that get a link of their own, ascending."""
    # Both ends of the window are included, so the range stops one past current + radius.
    nearby = range(max(1, current - radius), min(total_pages, current + radius) + 1)
    return sorted({1, total_pages, *nearby})


def pager_links(current: int, total_pages: int, radius: int = DEFAULT_RADIUS) -> list:
    """The page links for page `current` of a thread with `total_pages` pages.

    The first page, the last page and every page within `radius` of the current
    page (current - radius through current + radius, both included, as far as
    they exist) get a link, in ascending order and each once. Between two linked
    pages that are not consecutive goes a gap marker, GAP, standing for the pages
    in between; but where the gap would hide a single page, that page is linked
    instead, so a GAP always stands for at least two pages.

    Returns the links in order: page numbers as ints, gaps as GAP. For example,
    page 6 of 9 with radius 1 gives [1, GAP, 5, 6, 7, 8, 9].

    Requires total_pages >= 1, 1 <= current <= total_pages and radius >= 0.
    """
    _validate(current, total_pages, radius)
    links: list = []
    previous = None
    for page in _shown_pages(current, total_pages, radius):
        if previous is not None:
            hidden = page - previous - 1
            if hidden == 1:
                links.append(previous + 1)
            elif hidden > 1:
                links.append(GAP)
        links.append(page)
        previous = page
    return links
