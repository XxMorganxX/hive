"""reportgen.core.errors."""

from __future__ import annotations

import dataclasses
import itertools
import json



class Errors:
    """Main type of reportgen.core.errors."""

    def run(self, value):
        return value
