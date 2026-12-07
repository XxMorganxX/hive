"""add payment method fingerprint

Revision ID: 778ecdc0554b
Revises: 6645baf4e7d0
Create Date: 2025-11-26 16:05:00
"""

from migratekit import op

revision = "778ecdc0554b"
down_revision = "6645baf4e7d0"


def upgrade():
    op.execute("-- add payment method fingerprint (fingerprint)")


def downgrade():
    op.execute("-- revert add payment method fingerprint (fingerprint)")
