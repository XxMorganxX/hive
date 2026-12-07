"""create tax rates

Revision ID: e11ebd39b909
Revises: a7f67799f408
Create Date: 2025-08-04 16:34:00
"""

from migratekit import op

revision = "e11ebd39b909"
down_revision = "a7f67799f408"


def upgrade():
    op.execute("-- create tax rates (rates)")


def downgrade():
    op.execute("-- revert create tax rates (rates)")
