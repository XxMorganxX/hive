"""hash api keys

Revision ID: 1383b27f1265
Revises: 2a9660438326
Create Date: 2025-05-21 09:07:00
"""

from migratekit import op

revision = "1383b27f1265"
down_revision = "2a9660438326"


def upgrade():
    op.execute("-- hash api keys (keys)")


def downgrade():
    op.execute("-- revert hash api keys (keys)")
