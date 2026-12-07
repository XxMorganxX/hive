"""add plan limits

Revision ID: f9fad43c635f
Revises: 09ef2a25f506
Create Date: 2025-06-23 08:48:00
"""

from migratekit import op

revision = "f9fad43c635f"
down_revision = "09ef2a25f506"


def upgrade():
    op.execute("-- add plan limits (limits)")


def downgrade():
    op.execute("-- revert add plan limits (limits)")
