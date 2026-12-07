# Payroll inputs

- `employees.csv` lists every employee, their department and their base hourly rate in US dollars.
- `timesheets.csv` is the raw export from the time clock, one row per shift with the hours worked.
  The clock sometimes sends the same shift twice, so a shift can appear on two rows. Rows with the
  same `entry_id` are one shift: pay it once.
- The current pay period runs from Monday 2026-11-02 to Sunday 2026-11-15, both days included.
  The export also holds a few days either side of the period; those shifts belong to other periods.
  A shift belongs to the period of its `work_date`, all of its hours, even when it runs past midnight.
- Gross pay for a period is hours worked in the period times the hourly rate. There is no
  overtime premium and no tips in these files.
