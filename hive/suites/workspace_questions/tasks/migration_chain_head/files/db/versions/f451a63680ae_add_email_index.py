"""add email index

Revision ID: f451a63680ae
Revises: fd195f9eb822
Create Date: 2025-01-13 16:41:00
"""

from migratekit import op

revision = "f451a63680ae"
down_revision = "fd195f9eb822"


def upgrade():
    op.execute("-- add email index (index)")


def downgrade():
    op.execute("-- revert add email index (index)")
