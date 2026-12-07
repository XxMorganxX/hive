DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def int_to_base(n: int, base: int) -> str:
    if n == 0:
        return "0"
    magnitude = abs(n)
    digits = []
    while magnitude:
        magnitude, remainder = divmod(magnitude, base)
        digits.append(DIGITS[remainder])
    sign = "-" if n < 0 else ""
    return sign + "".join(reversed(digits))
