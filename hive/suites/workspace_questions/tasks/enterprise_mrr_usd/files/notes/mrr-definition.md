# How finance measures MRR

Monthly recurring revenue (MRR) on a given date is the monthly value of every subscription that
is active on that date.

- **Active.** A subscription is active on a date when `started_on` is on or before the date and
  `ended_on` is empty or after the date. A subscription that ends on the date is not active on it:
  `ended_on` is the first day it is no longer billed.
- **Monthly value.** Seats times the plan's `price_per_seat`. Prices are per billing period, so an
  annual plan's price covers twelve months: divide it by 12.
- **Currency.** Plans are priced in their own currency. Report MRR in US dollars using
  `finance/fx_rates.csv` (US dollars per one unit of the currency).
- **Segment.** A subscription belongs to the segment of its account in the CRM, whatever plan it
  is on. An Enterprise account on a Business plan is Enterprise MRR.
- **Internal accounts.** Accounts marked `is_internal = yes` are our own sandboxes and demos. They
  are never revenue and are left out.
- Round only the final figure.
