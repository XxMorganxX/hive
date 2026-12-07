"""backfill currency

Revision ID: a25860836366
Revises: 4ff122bef15c
Create Date: 2025-02-28 22:29:00
"""

from migratekit import op

revision = "a25860836366"
down_revision = "4ff122bef15c"


def upgrade():
    op.execute("-- backfill currency (currency)")


def downgrade():
    op.execute("-- revert backfill currency (currency)")
