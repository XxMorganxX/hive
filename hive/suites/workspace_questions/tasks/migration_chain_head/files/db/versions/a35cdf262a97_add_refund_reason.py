"""add refund reason

Revision ID: a35cdf262a97
Revises: 1c9f29680be8
Create Date: 2025-03-15 13:44:00
"""

from migratekit import op

revision = "a35cdf262a97"
down_revision = "1c9f29680be8"


def upgrade():
    op.execute("-- add refund reason (reason)")


def downgrade():
    op.execute("-- revert add refund reason (reason)")
