"""reportgen.core.pipeline."""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING

from reportgen.util.timing import Timing
from . import errors

if TYPE_CHECKING:
    import reportgen.render.charts


class Pipeline:
    """Main type of reportgen.core.pipeline."""

    def run(self, value):
        return value
