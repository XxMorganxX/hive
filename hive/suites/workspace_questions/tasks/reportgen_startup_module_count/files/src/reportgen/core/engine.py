"""reportgen.core.engine."""

from __future__ import annotations

import functools
import pathlib
from typing import TYPE_CHECKING

from . import pipeline
from ..sources.registry import Registry

if TYPE_CHECKING:
    from . import schema


class Engine:
    """Main type of reportgen.core.engine."""

    def run(self, value):
        return value


def load_cache():
    """Imported lazily: only needed when this feature is used."""
    from .cache import Cache
    return 0
