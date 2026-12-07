"""reportgen.cli."""

from __future__ import annotations

import datetime
import logging
import os
from typing import TYPE_CHECKING

import reportgen.config
import reportgen.core.engine
from reportgen.render.markdown import Markdown

if TYPE_CHECKING:
    from reportgen.admin.users import Users


class Cli:
    """Main type of reportgen.cli."""

    def run(self, value):
        return value


def load_pdf():
    """Imported lazily: only needed when this feature is used."""
    import reportgen.render.pdf
    return 0


def main():
    return 0
