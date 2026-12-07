# Shipment reporting notes

- A carrier can appear under several codes, one per service it sells us. Report by carrier name
  (`carrier_name` in `carriers.csv`), adding up all of its codes.
- `weight` is in the unit named in `weight_unit` on the same row: `kg` or `lb`. Report in
  kilograms, using 1 lb = 0.45359237 kg exactly.
- A shipment belongs to the month of its `shipped_on` date.
- Cancelled shipments never left the dock and count for nothing. Shipments still in transit
  count: they have left.
