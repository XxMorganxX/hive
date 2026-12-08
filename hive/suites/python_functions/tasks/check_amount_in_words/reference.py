ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _below_hundred(n):
    if n < 20:
        return ONES[n]
    return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")


def _below_thousand(n):
    if n < 100:
        return _below_hundred(n)
    rest = n % 100
    return ONES[n // 100] + " hundred" + (" " + _below_hundred(rest) if rest else "")


def _general(n):
    parts = []
    for size, name in ((1_000_000, "million"), (1_000, "thousand")):
        if n >= size:
            parts.append(_below_thousand(n // size) + " " + name)
            n %= size
    if n or not parts:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def check_amount_in_words(cents: int) -> str:
    dollars, rest = divmod(cents, 100)
    if 1100 <= dollars <= 9999 and (dollars // 100) % 10 != 0:
        words = _below_hundred(dollars // 100) + " hundred"
        if dollars % 100:
            words += " " + _below_hundred(dollars % 100)
    else:
        words = _general(dollars)
    unit = "dollar" if dollars == 1 else "dollars"
    return words[0].upper() + words[1:] + " and " + f"{rest:02d}" + "/100 " + unit
