"""add tenant id

Revision ID: f331f111b97c
Revises: b17002623b4a
Create Date: 2025-04-19 08:30:00
"""

from migratekit import op

revision = "f331f111b97c"
down_revision = "b17002623b4a"


def upgrade():
    op.execute("-- add tenant id (id)")


def downgrade():
    op.execute("-- revert add tenant id (id)")
