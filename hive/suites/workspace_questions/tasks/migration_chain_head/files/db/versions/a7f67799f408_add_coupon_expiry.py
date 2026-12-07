"""add coupon expiry

Revision ID: a7f67799f408
Revises: 371ed3d3ee6a
Create Date: 2025-07-25 10:47:00
"""

from migratekit import op

revision = "a7f67799f408"
down_revision = "371ed3d3ee6a"


def upgrade():
    op.execute("-- add coupon expiry (expiry)")


def downgrade():
    op.execute("-- revert add coupon expiry (expiry)")
