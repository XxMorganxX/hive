"""Accounts payable intake: checking batches of supplier invoices."""

from checks import AmountCheck, DuplicateCheck, PurchaseOrderCheck


class InvoiceIntake:
    """Checks the batches of invoices that arrive during one accounting period.

    One intake handles every batch of the period, in order, so duplicates are caught
    across batches (see checks.DuplicateCheck).
    """

    def __init__(self, approval_limit: int):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.checks = [
            PurchaseOrderCheck(self.errors),
            AmountCheck(self.errors, self.warnings, approval_limit),
            DuplicateCheck(self.errors),
        ]

    def run(self, batch: list[dict]) -> dict:
        """Check one batch and return its report.

        Every check runs on every invoice, invoice by invoice in batch order and in the
        order the checks are listed, and the report lists the messages in that order:
            {
                "accepted": [number of each invoice with no errors, in batch order],
                "errors": [this batch's error messages],
                "warnings": [this batch's warning messages],
            }
        A report covers its own batch only: messages about earlier batches never appear in
        it. The report belongs to the caller, and checking later batches never changes a
        report already returned.
        """
        del self.errors[:]
        del self.warnings[:]
        accepted = []
        for invoice in batch:
            errors_before = len(self.errors)
            for check in self.checks:
                check.check(invoice)
            if len(self.errors) == errors_before:
                accepted.append(invoice["number"])
        return {"accepted": accepted, "errors": list(self.errors), "warnings": list(self.warnings)}


def check_period(batches: list[list[dict]], approval_limit: int) -> list[dict]:
    """The reports for one period's batches, in order, all checked by one intake.

    Each invoice is {"supplier": name, "number": invoice number, "po": purchase order
    reference ("" if none), "amount": amount in cents}.
    """
    intake = InvoiceIntake(approval_limit)
    return [intake.run(batch) for batch in batches]
