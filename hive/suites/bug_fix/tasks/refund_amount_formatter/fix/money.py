"""Formatting money amounts for invoices and refund notes.

Amounts are held as whole cents (an int) so that sums stay exact; they are only turned
into text at the edge, by format_money.
"""

CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}


def _group_thousands(digits: str) -> str:
    """Insert a comma every three digits from the right: "1234567" -> "1,234,567"."""
    groups = []
    while len(digits) > 3:
        groups.append(digits[-3:])
        digits = digits[:-3]
    groups.append(digits)
    return ",".join(reversed(groups))


def format_money(cents: int, currency: str = "USD") -> str:
    """Format an amount held in cents for display: 123456 -> "$1,234.56".

    The whole units are grouped in threes with commas and the cents always take two
    digits. A currency in CURRENCY_SYMBOLS is shown by its symbol in front of the
    number; any other currency code is written after the number instead, separated by
    a space: format_money(123456, "CHF") -> "1,234.56 CHF".

    Negative amounts (refunds and credits) show the same digits as the positive amount
    with a minus sign at the very front, before the symbol: -123456 -> "-$1,234.56",
    and -123456 in CHF -> "-1,234.56 CHF". Zero is "$0.00".
    """
    # divmod floors towards minus infinity, so split the magnitude and add the sign after.
    sign = "-" if cents < 0 else ""
    whole, fraction = divmod(abs(cents), 100)
    number = f"{_group_thousands(str(whole))}.{fraction:02d}"
    symbol = CURRENCY_SYMBOLS.get(currency)
    if symbol is None:
        return f"{sign}{number} {currency}"
    return f"{sign}{symbol}{number}"
