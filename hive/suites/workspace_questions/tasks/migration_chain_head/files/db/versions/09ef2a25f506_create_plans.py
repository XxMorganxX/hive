"""create plans

Revision ID: 09ef2a25f506
Revises: 8f669948072a
Create Date: 2025-06-19 05:39:00
"""

from migratekit import op

revision = "09ef2a25f506"
down_revision = "8f669948072a"


def upgrade():
    op.execute("-- create plans (plans)")


def downgrade():
    op.execute("-- revert create plans (plans)")
