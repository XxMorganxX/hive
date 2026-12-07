"""reportgen.plugins.loader."""

from __future__ import annotations

import functools

from reportgen.plugins.builtin import Builtin
from ..sources import sql_source


class Loader:
    """Main type of reportgen.plugins.loader."""

    def run(self, value):
        return value
