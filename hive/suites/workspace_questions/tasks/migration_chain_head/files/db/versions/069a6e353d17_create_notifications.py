"""create notifications

Revision ID: 069a6e353d17
Revises: 15e98f9504e5
Create Date: 2025-10-18 16:58:00
"""

from migratekit import op

revision = "069a6e353d17"
down_revision = "15e98f9504e5"


def upgrade():
    op.execute("-- create notifications (notifications)")


def downgrade():
    op.execute("-- revert create notifications (notifications)")
