"""Quarterly performance fees for the fund's investor statements."""

from cents import fee_on_gain


def quarterly_fees(launch_nav: int, gross_navs: list[int], rate_percent: int) -> dict:
    """The performance fee charged at each quarter end, per unit of the fund.

    All NAVs (net asset values) are per unit, in whole cents. `launch_nav` is the NAV the
    units were first sold at. `gross_navs` holds the NAV at each quarter end, oldest first,
    before that quarter's performance fee is taken.

    The fee follows the high-water-mark rule in the fund's prospectus. The high-water mark
    starts at the launch NAV. At each quarter end, if the gross NAV is above the high-water
    mark, the fee is `rate_percent` percent of the amount by which it is above (rounded as
    cents.fee_on_gain describes); otherwise there is no fee. The net NAV is the gross NAV less
    the fee. After each quarter the high-water mark becomes the highest NAV the investors
    have actually kept: the larger of the mark so far and that quarter's net NAV (after the
    fee). Investors therefore never pay twice for the same gain, and pay again only on gains
    above the highest net NAV they have held.

    Returns {"quarters": [{"fee": cents, "net_nav": cents}, ...] one per quarter in order,
             "total_fee": the sum of the fees}.
    Requires 0 <= rate_percent <= 100 and positive NAVs.
    """
    if not 0 <= rate_percent <= 100:
        raise ValueError("rate_percent must be between 0 and 100")
    high_water_mark = launch_nav
    quarters = []
    for gross_nav in gross_navs:
        if gross_nav > high_water_mark:
            fee = fee_on_gain(gross_nav - high_water_mark, rate_percent)
        else:
            fee = 0
        net_nav = gross_nav - fee
        quarters.append({"fee": fee, "net_nav": net_nav})
        # The mark the next quarter is measured against.
        high_water_mark = max(high_water_mark, net_nav)
    return {"quarters": quarters, "total_fee": sum(quarter["fee"] for quarter in quarters)}
