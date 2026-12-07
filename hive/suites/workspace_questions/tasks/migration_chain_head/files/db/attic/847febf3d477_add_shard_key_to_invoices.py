"""add shard key to invoices

Revision ID: 847febf3d477
Revises: b8c8f5f8d73d
Create Date: 2025-12-04 16:05:00
"""

from migratekit import op

revision = "847febf3d477"
down_revision = "b8c8f5f8d73d"


def upgrade():
    op.execute("-- add shard key to invoices (invoices)")


def downgrade():
    op.execute("-- revert add shard key to invoices (invoices)")
