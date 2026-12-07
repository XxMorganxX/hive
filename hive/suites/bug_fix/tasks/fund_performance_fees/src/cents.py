"""Whole-cent arithmetic for fees."""


def fee_on_gain(gain_cents: int, rate_percent: int) -> int:
    """`rate_percent` percent of a non-negative gain, rounded to the nearest cent, halves up.

    Works in integers so that no binary floating-point error can creep in: the exact fee is
    gain * rate / 100 cents, and adding 50 before the floor division by 100 rounds it to the
    nearest whole cent with halves going up (gain 25, rate 10 is 2.5 cents and gives 3).
    """
    if gain_cents < 0:
        raise ValueError("gain must not be negative")
    return (gain_cents * rate_percent + 50) // 100
