"""create refunds

Revision ID: 1c9f29680be8
Revises: a25860836366
Create Date: 2025-03-07 08:27:00
"""

from migratekit import op

revision = "1c9f29680be8"
down_revision = "a25860836366"


def upgrade():
    op.execute("-- create refunds (refunds)")


def downgrade():
    op.execute("-- revert create refunds (refunds)")
