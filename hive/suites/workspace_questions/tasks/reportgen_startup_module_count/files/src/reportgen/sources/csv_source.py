"""reportgen.sources.csv_source."""

from __future__ import annotations

import functools
import itertools
import logging

from reportgen.util import text
from reportgen.util.dates import Dates


class CsvSource:
    """Main type of reportgen.sources.csv_source."""

    def run(self, value):
        return value
