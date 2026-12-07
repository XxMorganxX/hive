"""move payments to shards

Revision ID: d567b10b5f2c
Revises: 847febf3d477
Create Date: 2025-12-07 16:05:00
"""

from migratekit import op

revision = "d567b10b5f2c"
down_revision = "847febf3d477"


def upgrade():
    op.execute("-- move payments to shards (shards)")


def downgrade():
    op.execute("-- revert move payments to shards (shards)")
