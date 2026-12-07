"""Work out which pages a print job sends to the printer."""

from page_ranges import format_ranges, normalize, parse_ranges, subtract


def pages_to_print(selection: str, skip: str = "") -> str:
    """The pages to print, in the shortest written form.

    selection: the pages the user asked for, like "1-10, 15" (see parse_ranges).
    skip:      pages to leave out, in the same form, such as pages already printed.
               Skipped pages that are not in the selection change nothing.

    Returns the selected pages that are not skipped, as ascending, comma-separated
    items with no spaces: a run of two or more consecutive pages is written
    "first-last", a page with no selected neighbour on either side is written alone,
    and consecutive pages are always joined into one item. Nothing to print gives "".
    For example, selection "2-6, 9" with skip "4" gives "2-3,5-6,9".
    """
    wanted = normalize(parse_ranges(selection))
    return format_ranges(subtract(wanted, parse_ranges(skip)))
