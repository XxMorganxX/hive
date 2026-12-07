"""reportgen.core.cache."""

from __future__ import annotations

import dataclasses
import json
import os

from reportgen.util.retry import Retry


class Cache:
    """Main type of reportgen.core.cache."""

    def run(self, value):
        return value
