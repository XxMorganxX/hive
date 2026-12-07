"""reportgen.admin.console."""

from __future__ import annotations

import logging

from reportgen.admin.users import Users
from reportgen.admin import audit
from ..core import schema


class Console:
    """Main type of reportgen.admin.console."""

    def run(self, value):
        return value


def main():
    return 0
