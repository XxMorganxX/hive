"""reportgen.config."""

from __future__ import annotations

import itertools
import logging
import os

from reportgen.util.paths import Paths
from .version import Version


class Config:
    """Main type of reportgen.config."""

    def run(self, value):
        return value
