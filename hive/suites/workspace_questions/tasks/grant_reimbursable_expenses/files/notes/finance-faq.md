# Finance FAQ

**What currency is a claim in?** The one in its `currency` column. `amount` is in that currency.

**How do I convert to US dollars?** Multiply the amount by the rate in `finance/fx-rates.json`
for the claim's currency and for the calendar month of the claim's date. US dollar claims need
no conversion. Do not round the converted amounts; round only a final total, to the cent.

**Which period does a report cover?** The claims whose `date` falls in the period. When a claim
was submitted does not matter.
