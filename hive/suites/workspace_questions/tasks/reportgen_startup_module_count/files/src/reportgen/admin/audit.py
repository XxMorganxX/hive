"""reportgen.admin.audit."""

from __future__ import annotations

import dataclasses
import functools

from reportgen.util.dates import Dates
from reportgen.sources.sql_source import SqlSource


class Audit:
    """Main type of reportgen.admin.audit."""

    def run(self, value):
        return value
