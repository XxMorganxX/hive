"""create credit notes

Revision ID: 9dfc12061a5e
Revises: 018f7b5ea869
Create Date: 2025-08-19 08:07:00
"""

from migratekit import op

revision = "9dfc12061a5e"
down_revision = "018f7b5ea869"


def upgrade():
    op.execute("-- create credit notes (notes)")


def downgrade():
    op.execute("-- revert create credit notes (notes)")
