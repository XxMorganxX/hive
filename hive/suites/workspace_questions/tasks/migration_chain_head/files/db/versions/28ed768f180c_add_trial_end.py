"""add trial end

Revision ID: 28ed768f180c
Revises: 227df506e3d1
Create Date: 2025-07-09 19:35:00
"""

from migratekit import op

revision = "28ed768f180c"
down_revision = "227df506e3d1"


def upgrade():
    op.execute("-- add trial end (end)")


def downgrade():
    op.execute("-- revert add trial end (end)")
