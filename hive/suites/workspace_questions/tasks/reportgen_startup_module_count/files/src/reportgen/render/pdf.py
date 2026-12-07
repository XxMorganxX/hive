"""reportgen.render.pdf."""

from __future__ import annotations

import dataclasses
import datetime
import os

from .charts import Charts
from reportgen.util import retry


class Pdf:
    """Main type of reportgen.render.pdf."""

    def run(self, value):
        return value
