"""Unit prices and cached quote totals for the wholesale counter."""


class PriceBook:
    """Products, their categories, and each category's discount.

    A product's unit price is its list price less its category's discount (a whole
    percentage), rounded down to a whole cent. A quote is the unit price times the
    quantity. Quotes are cached because the counter asks for the same ones all day, but
    a quote must always equal what a fresh calculation from the current price book
    would give.
    """

    def __init__(self, products: dict[str, dict], discounts: dict[str, int]):
        # products: {sku: {"list_cents": int, "category": str}}
        self._products = {sku: dict(details) for sku, details in products.items()}
        self._discounts = dict(discounts)
        self._quotes: dict[tuple[str, int], int] = {}

    def unit_cents(self, sku: str) -> int:
        product = self._products[sku]
        percent = self._discounts.get(product["category"], 0)
        return product["list_cents"] * (100 - percent) // 100

    def quote(self, sku: str, quantity: int) -> int | None:
        """Total in cents for `quantity` of `sku`, or None for an unknown product."""
        if sku not in self._products:
            return None
        key = (sku, quantity)
        if key not in self._quotes:
            self._quotes[key] = self.unit_cents(sku) * quantity
        return self._quotes[key]

    def set_list_price(self, sku: str, list_cents: int) -> None:
        if sku in self._products:
            self._products[sku]["list_cents"] = list_cents
            self._forget(sku)

    def move(self, sku: str, category: str) -> None:
        if sku in self._products:
            self._products[sku]["category"] = category
            self._forget(sku)

    def set_discount(self, category: str, percent: int) -> None:
        self._discounts[category] = percent
        for sku, product in self._products.items():
            if product["category"] == category:
                self._forget(sku)

    def _forget(self, sku: str) -> None:
        """Drop every cached quote for `sku`, whatever its quantity."""
        for key in [key for key in self._quotes if key[0] == sku]:
            del self._quotes[key]
