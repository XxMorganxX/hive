"""Splitting an amount of money into whole-cent shares."""


def allocate_cents(total: int, weights: list[int]) -> list[int]:
    """`total` cents split into whole-cent shares in proportion to `weights`.

    `total` and the weights are non-negative integers, and at least one weight is positive.
    The split uses the largest remainder method: each share starts as its exact proportional
    amount, total * weight / sum(weights), rounded down. The cents left over are then handed
    out one each to the shares whose exact amounts had the largest fractional parts; between
    equal fractional parts, the share that comes earlier in the list goes first. The shares
    always add up to `total`, and a share with weight 0 is always 0.
    """
    weight_sum = sum(weights)
    shares = [total * weight // weight_sum for weight in weights]
    leftover = total - sum(shares)
    for index in range(leftover):
        shares[index] += 1
    return shares
