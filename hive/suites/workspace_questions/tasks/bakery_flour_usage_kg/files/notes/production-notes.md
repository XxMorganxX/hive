# Production notes

- Each month's production log is `production/<YYYY-MM>.csv`: one row per date, line and recipe,
  with the number of batches mixed.
- Recipe quantities in `recipes.json` are for one full batch.
- Lines 1 and 3 have the large spiral mixers and always mix full batches.
- Line 2 has the small mixer. Every batch logged on line 2 is a half batch and uses half of the
  recipe's quantities.
- The bakery is closed on Mondays, so there are no rows for them.
