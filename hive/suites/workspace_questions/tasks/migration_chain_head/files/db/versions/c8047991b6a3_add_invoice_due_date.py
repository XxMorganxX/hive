"""add invoice due date

Revision ID: c8047991b6a3
Revises: 05c7c973d754
Create Date: 2025-11-08 01:30:00
"""

from migratekit import op

revision = "c8047991b6a3"
down_revision = "05c7c973d754"


def upgrade():
    op.execute("-- add invoice due date (date)")


def downgrade():
    op.execute("-- revert add invoice due date (date)")
