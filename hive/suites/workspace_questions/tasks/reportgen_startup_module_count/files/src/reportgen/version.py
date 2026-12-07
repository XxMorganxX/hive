"""reportgen.version."""

from __future__ import annotations

import dataclasses
import re



class Version:
    """Main type of reportgen.version."""

    def run(self, value):
        return value


VERSION = "2.6.0"
