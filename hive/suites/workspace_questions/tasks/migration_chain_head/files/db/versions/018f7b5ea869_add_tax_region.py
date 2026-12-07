"""add tax region

Revision ID: 018f7b5ea869
Revises: e11ebd39b909
Create Date: 2025-08-11 02:16:00
"""

from migratekit import op

revision = "018f7b5ea869"
down_revision = "e11ebd39b909"


def upgrade():
    op.execute("-- add tax region (region)")


def downgrade():
    op.execute("-- revert add tax region (region)")
