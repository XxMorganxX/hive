def allocate_cents(total_cents: int, weights: list[int]) -> list[int]:
    weight_sum = sum(weights)
    # Integer arithmetic keeps the remainders exact: entry i's fractional part is remainder / weight_sum.
    shares = [total_cents * weight // weight_sum for weight in weights]
    remainders = [total_cents * weight % weight_sum for weight in weights]
    leftover = total_cents - sum(shares)
    by_remainder = sorted(range(len(weights)), key=lambda index: (-remainders[index], index))
    for index in by_remainder[:leftover]:
        shares[index] += 1
    return shares
