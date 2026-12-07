"""Card checkout for a batch of invoices, with the card fee passed on to the customer."""

from fees import CARD_FEES, gross_up, processing_fee


def card_checkout(invoices: list[int], card: str) -> dict:
    """What the customer is charged to pay `invoices` (amounts in cents) by card.

    Each invoice is charged separately: its charge is gross_up(amount, card), so that after
    the processor takes its fee we receive at least the invoice amount.

    Returns:
        {
            "lines": [[amount, charge, fee], ...] for each invoice, in the order given,
            "charged": the sum of the charges,
            "fees": the sum of the fees,
            "received": what we keep, the charges less the fees,
        }
    """
    if card not in CARD_FEES:
        raise ValueError(f"unknown card type: {card!r}")
    lines = []
    for amount in invoices:
        if amount <= 0:
            raise ValueError(f"invoice amounts must be positive, got {amount}")
        charge = gross_up(amount, card)
        lines.append([amount, charge, processing_fee(charge, card)])
    charged = sum(charge for _, charge, _ in lines)
    fees = sum(fee for _, _, fee in lines)
    return {"lines": lines, "charged": charged, "fees": fees, "received": charged - fees}
