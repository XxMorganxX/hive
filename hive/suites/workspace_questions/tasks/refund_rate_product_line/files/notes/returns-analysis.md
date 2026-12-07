# Returns analysis method

We compare product lines by refund rate: refunded amount divided by gross sales, for one set of
orders.

- **Which orders.** A quarter's figures cover the orders placed in that quarter, by `ordered_on` in
  `sales/order_lines.csv`. Q3 2026 is July 1 to September 30.
- **Gross sales.** `qty` times `unit_price` for every line of those orders, grouped by the product
  line of the line's `sku` (see `catalog/products.csv`).
- **Refunds.** A refund counts toward the quarter in which its order was placed, not the quarter in
  which the money went back. Refunds for Q3 orders are still arriving in October and November.
  A refund belongs to the product line of its `sku`.
- **Duplicates.** The payment processor retries webhooks, so the same refund can be recorded more
  than once. A `refund_id` is one refund however many times it appears.
- Refunds whose order is not in the sales export were for orders placed before the export starts.
  They belong to no quarter we report on.
