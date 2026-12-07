"""Expense claim summaries for staff travel."""

from amounts import format_amount, parse_amount
from conversion import convert


def claim_summary(lines: list[list[str]], home: str, rates: dict[str, str]) -> dict:
    """Summarise one expense claim in the claimant's home currency.

    `lines` holds one [description, amount, currency] per receipt, with the amount written
    as on the receipt (see amounts.parse_amount). `home` is the currency the claim is paid
    in, and `rates[code]` is the rate for converting currency `code` into `home` (see
    conversion.convert); home-currency receipts need no rate.

    Each receipt is converted on its own and rounded, and the total is the sum of the
    rounded receipts. Returns:
        {
            "lines": [[description, home amount as text], ...] in receipt order,
            "total": the claim total in the home currency, as text,
            "by_currency": {code: total of that currency's receipts in that currency,
                            as text, ...} in currency-code order,
        }
    Amounts are written as amounts.format_amount writes them.
    """
    converted_lines = []
    total = 0
    spent: dict[str, int] = {}
    for description, text, code in lines:
        amount = parse_amount(text, code)
        spent[code] = spent.get(code, 0) + amount
        in_home = convert(amount, code, home, rates.get(code, "1"))
        total += in_home
        converted_lines.append([description, format_amount(in_home, home)])
    return {
        "lines": converted_lines,
        "total": format_amount(total, home),
        "by_currency": {code: format_amount(spent[code], code) for code in sorted(spent)},
    }
