"""Replaying a day at the wholesale counter: price changes and the quotes asked for."""

from pricebook import PriceBook


def replay_day(products: dict[str, dict], discounts: dict[str, int], actions: list[list]) -> list[int | None]:
    """Apply the day's actions in order and return the result of every quote, in order.

    `products` is {sku: {"list_cents": int, "category": str}} and `discounts` is
    {category: percent}. Each action is one of:
        ["quote", sku, quantity]       ask for a quote
        ["price", sku, list_cents]     change a product's list price
        ["move", sku, category]        move a product to another category
        ["discount", category, percent]  set a category's discount
    Changes to unknown products are ignored; a quote for one is None.
    """
    book = PriceBook(products, discounts)
    results: list[int | None] = []
    for kind, subject, value in actions:
        if kind == "quote":
            results.append(book.quote(subject, value))
        elif kind == "price":
            book.set_list_price(subject, value)
        elif kind == "move":
            book.move(subject, value)
        elif kind == "discount":
            book.set_discount(subject, value)
        else:
            raise ValueError(f"unknown action {kind!r}")
    return results
