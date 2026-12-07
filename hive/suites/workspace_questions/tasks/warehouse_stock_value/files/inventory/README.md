# Inventory exports

- `stock_levels.csv` is the end-of-day stock count from 2026-11-27, one row per warehouse and SKU.
  `on_hand` is a count of single units. A SKU with no row in a warehouse is not stocked there.
- Product details, including what each unit cost us, are in the catalog (`catalog/products.csv`).
- Stock is valued at unit cost (`unit_cost_usd`), never at list price.
