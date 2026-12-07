"""Reference answer for regional_flags_enabled_count: run with the task's files/ tree as the working directory.

Per flags/README.md: start from flags/defaults.ini, apply flags/regions/eu-west.ini on top
(section + key identifies a flag), and count the flags whose effective value is true.
"""

import configparser

effective = {}
for path in ("flags/defaults.ini", "flags/regions/eu-west.ini"):
    parser = configparser.ConfigParser()
    parser.read(path, encoding="utf-8")
    for section in parser.sections():
        for key, value in parser.items(section):
            effective[(section, key)] = parser.getboolean(section, key)
print(sum(effective.values()))
