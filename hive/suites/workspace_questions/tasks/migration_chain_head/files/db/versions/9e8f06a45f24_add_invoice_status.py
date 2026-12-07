"""add invoice status

Revision ID: 9e8f06a45f24
Revises: 9071b475fb42
Create Date: 2025-01-30 00:13:00
"""

from migratekit import op

revision = "9e8f06a45f24"
down_revision = "9071b475fb42"


def upgrade():
    op.execute("-- add invoice status (status)")


def downgrade():
    op.execute("-- revert add invoice status (status)")
