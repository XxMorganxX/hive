def repeating_decimal(numerator: int, denominator: int) -> str:
    sign = "-" if (numerator < 0) != (denominator < 0) and numerator != 0 else ""
    whole, remainder = divmod(abs(numerator), abs(denominator))
    if remainder == 0:
        return f"{sign}{whole}"
    digits: list[str] = []
    # The first position each remainder was seen at: a repeat marks where the repeating block starts.
    seen_at: dict[int, int] = {}
    while remainder and remainder not in seen_at:
        seen_at[remainder] = len(digits)
        digit, remainder = divmod(remainder * 10, abs(denominator))
        digits.append(str(digit))
    if remainder == 0:
        fraction = "".join(digits)
    else:
        start = seen_at[remainder]
        fraction = "".join(digits[:start]) + "(" + "".join(digits[start:]) + ")"
    return f"{sign}{whole}.{fraction}"
