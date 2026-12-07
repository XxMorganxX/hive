"""Invoice totals for the shop's billing run."""

from money import format_money, parse_money, round_to_cents

PERCENT = 100


def invoice_total(lines: list[tuple[str, int, str]], tax_percent: str) -> dict:
    """The line amounts, subtotal, tax and total of one invoice.

    `lines` holds (description, quantity, unit_price) for each invoice line: quantity is a
    positive integer and unit_price is money text (see money.parse_money). A negative unit price
    is a discount or credit line. `tax_percent` is the tax rate as text, such as "8.875".

    - Each line's amount is quantity times unit price, rounded to cents.
    - The subtotal is the sum of the rounded line amounts.
    - The tax is the subtotal times tax_percent / 100, rounded to cents.
    - The total is the subtotal plus the tax.
    All rounding follows money.round_to_cents.

    Returns:
        {"lines": [each line's amount as text, in order], "subtotal": text, "tax": text,
         "total": text}, with every amount written by money.format_money.
    """
    line_amounts = [round_to_cents(quantity * parse_money(unit_price)) for _, quantity, unit_price in lines]
    subtotal = sum(line_amounts, start=parse_money("0"))
    tax = round_to_cents(subtotal * parse_money(tax_percent) / PERCENT)
    return {
        "lines": [format_money(amount) for amount in line_amounts],
        "subtotal": format_money(subtotal),
        "tax": format_money(tax),
        "total": format_money(subtotal + tax),
    }
