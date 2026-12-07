# Finance reporting rules

- All management reports are in euros. Convert each invoice from its own currency (the `currency`
  column on the invoice) using `finance/fx_rates.csv`, which gives how many euros one unit of each
  currency is worth. Use the rate for the quarter in which the invoice was issued.
- An invoice belongs to the quarter of its `issued_on` date.
- Void invoices were cancelled and are left out of every total. Every other status counts.
- Regions follow the customer's country in the CRM:
  - Nordics: Sweden (SE), Norway (NO), Denmark (DK), Finland (FI) and Iceland (IS).
  - DACH, Benelux, UK and Ireland, North America and Rest of Europe are defined in the regional
    sales handbook and are not needed for Nordic reports.
- Round only the final total, to the cent.
