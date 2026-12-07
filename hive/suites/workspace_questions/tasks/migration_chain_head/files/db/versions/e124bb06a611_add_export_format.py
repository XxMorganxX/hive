"""add export format

Revision ID: e124bb06a611
Revises: 71d11513d9a8
Create Date: 2025-09-19 12:47:00
"""

from migratekit import op

revision = "e124bb06a611"
down_revision = "71d11513d9a8"


def upgrade():
    op.execute("-- add export format (format)")


def downgrade():
    op.execute("-- revert add export format (format)")
