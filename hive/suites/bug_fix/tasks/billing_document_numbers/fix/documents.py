"""Billing documents, each numbered in the sequence of its kind."""


class Document:
    """A numbered billing document.

    Numbering: a class that sets `next_number` in its own class body owns a sequence.
    A subclass that doesn't set its own draws its numbers from the nearest parent class
    that does, so a RecurringInvoice is numbered in the invoice sequence, while a
    RefundNote, which sets its own, has a sequence of its own. Each new document takes
    the next number of its sequence. A number is shown as "<prefix>-<4 digits>",
    e.g. "INV-0007".
    """

    prefix = "DOC"
    next_number = 1

    def __init__(self, customer: str, amount_cents: int):
        self.customer = customer
        self.amount_cents = amount_cents
        # Assigning through self (or type(self)) would create a new attribute on the
        # instance (or subclass) and shadow the sequence; update the class that owns it.
        owner = next(cls for cls in type(self).__mro__ if "next_number" in vars(cls))
        self.number = f"{self.prefix}-{owner.next_number:04d}"
        owner.next_number += 1


class Invoice(Document):
    prefix = "INV"
    next_number = 1


class RecurringInvoice(Invoice):
    """An invoice raised automatically every month; an invoice in every other respect."""


class CreditNote(Document):
    prefix = "CN"
    next_number = 1

    def __init__(self, customer: str, amount_cents: int):
        super().__init__(customer, -abs(amount_cents))


class RefundNote(CreditNote):
    """A credit note paid out as a refund; refunds are numbered separately."""

    prefix = "RF"
    next_number = 1


KINDS = {
    "invoice": Invoice,
    "recurring": RecurringInvoice,
    "credit": CreditNote,
    "refund": RefundNote,
}


def _with_subclasses(cls: type) -> list[type]:
    found = [cls]
    for subclass in cls.__subclasses__():
        found.extend(_with_subclasses(subclass))
    return found


def reset_sequences() -> None:
    """Restart every sequence at 1."""
    for cls in _with_subclasses(Document):
        if "next_number" in vars(cls):
            cls.next_number = 1
