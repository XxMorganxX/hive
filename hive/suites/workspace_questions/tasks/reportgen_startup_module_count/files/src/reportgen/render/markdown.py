"""reportgen.render.markdown."""

from __future__ import annotations

import pathlib
from typing import TYPE_CHECKING

from ..util import text

if TYPE_CHECKING:
    import reportgen.render.theme


class Markdown:
    """Main type of reportgen.render.markdown."""

    def run(self, value):
        return value
