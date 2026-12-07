"""create dunning attempts

Revision ID: 6645baf4e7d0
Revises: c8047991b6a3
Create Date: 2025-11-19 09:29:00
"""

from migratekit import op

revision = "6645baf4e7d0"
down_revision = "c8047991b6a3"


def upgrade():
    op.execute("-- create dunning attempts (attempts)")


def downgrade():
    op.execute("-- revert create dunning attempts (attempts)")
