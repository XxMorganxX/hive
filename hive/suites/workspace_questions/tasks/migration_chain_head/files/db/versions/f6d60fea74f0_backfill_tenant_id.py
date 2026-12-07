"""backfill tenant id

Revision ID: f6d60fea74f0
Revises: f331f111b97c
Create Date: 2025-04-28 12:47:00
"""

from migratekit import op

revision = "f6d60fea74f0"
down_revision = "f331f111b97c"


def upgrade():
    op.execute("-- backfill tenant id (id)")


def downgrade():
    op.execute("-- revert backfill tenant id (id)")
