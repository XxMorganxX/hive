"""Issuing a day's billing documents in one batch."""

from documents import KINDS, reset_sequences


def issue_documents(requests: list[list]) -> dict:
    """Issue one document per request, in order. Numbering restarts at 1 for every batch.

    Each request is [kind, customer, amount_cents], where kind is "invoice",
    "recurring", "credit" or "refund" (see documents.py). Credit and refund notes
    always carry a negative amount. A request of an unknown kind is skipped.

    Returns {"documents": [{"number", "customer", "amount_cents"} for each document issued],
             "skipped": number of requests skipped,
             "balance": {customer: sum of their documents' amounts}}.
    """
    reset_sequences()
    documents, skipped, balance = [], 0, {}
    for kind, customer, amount_cents in requests:
        cls = KINDS.get(kind)
        if cls is None:
            skipped += 1
            continue
        document = cls(customer, amount_cents)
        documents.append(
            {"number": document.number, "customer": document.customer, "amount_cents": document.amount_cents}
        )
        balance[customer] = balance.get(customer, 0) + document.amount_cents
    return {"documents": documents, "skipped": skipped, "balance": balance}
