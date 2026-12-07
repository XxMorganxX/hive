"""The group bill splitter: who owes what after a shared meal."""

from allocation import allocate_cents

PERCENT = 100


def split_bill(orders: dict[str, list[int]], shared: list[tuple[int, list[str]]], service_percent: int) -> dict:
    """Each diner's share of a group bill, in cents.

    - `orders` maps each diner to the prices, in cents, of the dishes they had on their own.
    - `shared` lists (price, diners) for each dish that several diners shared. Its price is
      split equally among those diners, in the order they are listed.
    - The service charge is `service_percent` percent of the whole food bill, rounded to the
      nearest cent with half a cent rounded up. It is split in proportion to each diner's food,
      meaning their own dishes plus their parts of shared dishes, with the diners taken in
      name order.
    Every split is made with allocation.allocate_cents, so nobody pays a fraction of a cent.
    The diners are everyone named in `orders` or in a shared dish.

    Returns:
        {
            "food": {diner: cents}, "service": {diner: cents}, "total": {diner: cents},
            "bill_total": the food bill plus the service charge,
        }
        with the diners in name order in every mapping.
    """
    diners = sorted(set(orders) | {diner for _, sharers in shared for diner in sharers})
    food = {diner: sum(orders.get(diner, [])) for diner in diners}
    for price, sharers in shared:
        for diner, part in zip(sharers, allocate_cents(price, [1] * len(sharers))):
            food[diner] += part

    food_bill = sum(food.values())
    service_charge = (food_bill * service_percent * 2 + PERCENT) // (2 * PERCENT)  # half up
    if food_bill:
        service_parts = allocate_cents(service_charge, [food[diner] for diner in diners])
    else:
        service_parts = [0] * len(diners)
    service = dict(zip(diners, service_parts))

    return {
        "food": food,
        "service": service,
        "total": {diner: food[diner] + service[diner] for diner in diners},
        "bill_total": food_bill + service_charge,
    }
