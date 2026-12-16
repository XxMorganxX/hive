def _parse(price: str) -> tuple[str, int]:
    """Return (kind, signed amount in the price's own cents)."""
    sign = 1
    if price.startswith("("):
        sign, price = -1, price[1:-1]
    if price.startswith("$"):
        whole, _, frac = price[1:].partition(".")
        return "usd", sign * (int(whole.replace(",", "")) * 100 + int(frac or 0))
    if price.endswith(" €"):
        whole, _, frac = price[:-2].partition(",")
        return "eur", sign * (int(whole.replace(".", "")) * 100 + int(frac or 0))
    return "usd", sign * int(price[:-1])  # cents, written with ¢


def total_mixed_prices(prices: list[str], eur_rate: int) -> str:
    total = 0
    for price in prices:
        kind, amount = _parse(price)
        if kind == "eur":
            # US cents = amount * eur_rate / 10000, nearest, halves away from zero, exact integers.
            magnitude, remainder = divmod(abs(amount) * eur_rate, 10000)
            if remainder * 2 >= 10000:
                magnitude += 1
            amount = magnitude if amount >= 0 else -magnitude
        total += amount
    dollars, cents = divmod(abs(total), 100)
    text = f"${dollars:,}.{cents:02d}"
    return "-" + text if total < 0 else text
