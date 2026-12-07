"""create coupons

Revision ID: 371ed3d3ee6a
Revises: 28ed768f180c
Create Date: 2025-07-17 03:22:00
"""

from migratekit import op

revision = "371ed3d3ee6a"
down_revision = "28ed768f180c"


def upgrade():
    op.execute("-- create coupons (coupons)")


def downgrade():
    op.execute("-- revert create coupons (coupons)")
