"""create subscriptions

Revision ID: 227df506e3d1
Revises: f9fad43c635f
Create Date: 2025-07-03 13:27:00
"""

from migratekit import op

revision = "227df506e3d1"
down_revision = "f9fad43c635f"


def upgrade():
    op.execute("-- create subscriptions (subscriptions)")


def downgrade():
    op.execute("-- revert create subscriptions (subscriptions)")
