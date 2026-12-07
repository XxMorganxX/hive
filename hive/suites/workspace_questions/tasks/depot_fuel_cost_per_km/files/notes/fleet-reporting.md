# Fleet cost reporting

Fuel efficiency is compared across depots as fuel cost in euros per 100 km.

- A vehicle reports to its home depot in `fleet/vehicles.csv`, wherever it drove or refuelled.
- `distance` in `fleet/trips.csv` is in the vehicle's odometer unit (`odometer_unit`): `km` or
  `mi`. Convert miles with 1 mi = 1.609344 km. Most, but not all, UK vehicles read in miles.
- Fuel purchases are in the currency on the receipt (`currency`). Convert each one to euros at the
  rate in `finance/fx_monthly.csv` for the month in which it was bought.
- A month's figure uses the trips and the fuel purchases dated in that month.
- Cost per 100 km = total fuel cost in euros / total kilometres x 100. Round only at the end.
