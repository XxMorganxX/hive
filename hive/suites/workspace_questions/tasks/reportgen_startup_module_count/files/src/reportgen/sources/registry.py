"""reportgen.sources.registry."""

from __future__ import annotations

import datetime
import logging

from reportgen.sources.csv_source import CsvSource


class Registry:
    """Main type of reportgen.sources.registry."""

    def run(self, value):
        return value


def load_http_source():
    """Imported lazily: only needed when this feature is used."""
    from reportgen.sources.http_source import HttpSource
    return 0


def load_loader():
    """Imported lazily: only needed when this feature is used."""
    import reportgen.plugins.loader
    return 1
