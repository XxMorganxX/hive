"""The station car park's tariff. All amounts are in pence."""

GRACE_MINUTES = 20
HOURLY_PENCE = 280
DAILY_MAXIMUM_PENCE = 1500


def format_pence(pence: int) -> str:
    """An amount for the receipt: 1500 is "£15.00", 280 is "£2.80"."""
    pounds, rest = divmod(pence, 100)
    return f"£{pounds}.{rest:02d}"
