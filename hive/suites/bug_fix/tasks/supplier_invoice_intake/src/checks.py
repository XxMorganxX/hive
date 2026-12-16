"""The individual checks run on every supplier invoice.

Each check is built with the lists it reports into and appends one message per problem
it finds. A message starts with the invoice's supplier and number, as in
"Acme 1042: missing purchase order".
"""


def label(invoice: dict) -> str:
    return f"{invoice['supplier']} {invoice['number']}"


class PurchaseOrderCheck:
    """Every invoice must quote the purchase order it bills against (error otherwise)."""

    def __init__(self, errors: list[str]):
        self.errors = errors

    def check(self, invoice: dict) -> None:
        if not invoice.get("po", "").strip():
            self.errors.append(f"{label(invoice)}: missing purchase order")


class AmountCheck:
    """The amount, in cents, must be above zero (error); an amount above the approval
    limit is accepted but flagged for a second signature (warning)."""

    def __init__(self, errors: list[str], warnings: list[str], limit: int):
        self.errors = errors
        self.warnings = warnings
        self.limit = limit

    def check(self, invoice: dict) -> None:
        amount = invoice["amount"]
        if amount <= 0:
            self.errors.append(f"{label(invoice)}: amount must be above zero")
        elif amount > self.limit:
            self.warnings.append(f"{label(invoice)}: {amount} is over the approval limit")


class DuplicateCheck:
    """A supplier must not bill the same invoice number twice (error).

    An invoice is a duplicate when an invoice with the same supplier and number has already
    been through this check, in the same batch or in any earlier one, whether or not that
    earlier invoice was accepted. Suppliers often resend last week's invoices, so the
    numbers seen are remembered for the life of the check.
    """

    def __init__(self, errors: list[str]):
        self.errors = errors
        self.seen: set[tuple[str, str]] = set()

    def check(self, invoice: dict) -> None:
        key = (invoice["supplier"], invoice["number"])
        if key in self.seen:
            self.errors.append(f"{label(invoice)}: duplicate of an invoice already received")
        self.seen.add(key)
