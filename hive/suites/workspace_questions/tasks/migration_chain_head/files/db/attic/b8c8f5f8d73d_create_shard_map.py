"""create shard map

Revision ID: b8c8f5f8d73d
Revises: 2f2326f210d3
Create Date: 2025-11-29 16:05:00
"""

from migratekit import op

revision = "b8c8f5f8d73d"
down_revision = "2f2326f210d3"


def upgrade():
    op.execute("-- create shard map (map)")


def downgrade():
    op.execute("-- revert create shard map (map)")
