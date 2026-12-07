"""add credit note pdf

Revision ID: 044d62fc3266
Revises: 9dfc12061a5e
Create Date: 2025-08-22 08:24:00
"""

from migratekit import op

revision = "044d62fc3266"
down_revision = "9dfc12061a5e"


def upgrade():
    op.execute("-- add credit note pdf (pdf)")


def downgrade():
    op.execute("-- revert add credit note pdf (pdf)")
