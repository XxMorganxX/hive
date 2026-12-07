# Outpatient reporting definitions

These definitions apply to every monthly report.

## No-show rate

- No-show rate = no-shows / (attended + no-shows), as a percentage.
- Cancelled appointments, whether cancelled by the patient (`cancelled_patient`) or by the clinic
  (`cancelled_clinic`), are left out of both the top and the bottom of the ratio.
- Patients who arrive more than 15 minutes late are still seen as a courtesy, so the front desk
  records them as `attended` with the minutes late in `late_minutes`. For reporting, an arrival
  more than 15 minutes late counts as a no-show. Arriving exactly 15 minutes late is on time.
- An appointment belongs to the month of its `date`.
- An appointment's department is the department of its clinician.
