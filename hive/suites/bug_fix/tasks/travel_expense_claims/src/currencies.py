"""Currency facts the expense tool relies on."""

# How many digits each currency has after the decimal point (its ISO 4217 minor unit).
# Every amount in the tool is held as a whole number of the currency's smallest unit:
# cents for EUR, whole yen for JPY, fils (thousandths of a dinar) for KWD.
MINOR_DIGITS = {
    "EUR": 2,
    "USD": 2,
    "GBP": 2,
    "CHF": 2,
    "JPY": 0,
    "KRW": 0,
    "ISK": 0,
    "KWD": 3,
    "BHD": 3,
    "JOD": 3,
}


def minor_digits(code: str) -> int:
    """Digits after the decimal point for currency `code`; KeyError if we don't support it."""
    return MINOR_DIGITS[code]
