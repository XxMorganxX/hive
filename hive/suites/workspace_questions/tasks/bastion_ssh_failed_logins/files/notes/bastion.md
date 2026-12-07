# Bastion host

`bastion` is the only SSH entry point into the production network. Its auth log for the week of
2 to 8 November 2026 is in `logs/auth.log`. Staff log in with their directory username
(`directory/staff.csv`). `root` and other names that are not in the directory are not staff;
most of those attempts come from internet scanners.
