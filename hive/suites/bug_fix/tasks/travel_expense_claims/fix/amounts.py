"""Reading and writing amounts of money as text."""

from currencies import minor_digits


def parse_amount(text: str, code: str) -> int:
    """The amount written in `text`, in the smallest unit of currency `code`.

    `text` is how a receipt prints the amount: digits, optionally grouped in thousands with
    commas, then optionally a decimal point and at most as many digits as the currency has
    after its decimal point. Missing trailing digits count as zeros, so "12.5" EUR is 1250
    cents and "3.25" KWD is 3250 fils. A currency with no decimal digits (JPY) is written
    without a decimal point: "12,500" JPY is 12500 yen.
    """
    digits = minor_digits(code)
    whole, _, fraction = text.strip().replace(",", "").partition(".")
    return int(whole) * 10**digits + int(fraction.ljust(digits, "0") or 0)


def format_amount(amount: int, code: str) -> str:
    """`amount` (in the smallest unit of `code`) written the way reports show it.

    The whole part is grouped in thousands with commas, followed by a decimal point and
    exactly as many digits as the currency has after its decimal point (none, and no
    decimal point, for JPY), then a space and the currency code:
    "1,234.50 EUR", "12,500 JPY", "3.250 KWD".
    """
    digits = minor_digits(code)
    if digits == 0:
        return f"{amount:,} {code}"
    whole, fraction = divmod(amount, 10**digits)
    return f"{whole:,}.{fraction:0{digits}d} {code}"
