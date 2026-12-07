"""add currency to payments

Revision ID: 4ff122bef15c
Revises: f7ca2e5c1eb6
Create Date: 2025-02-18 16:04:00
"""

from migratekit import op

revision = "4ff122bef15c"
down_revision = "f7ca2e5c1eb6"


def upgrade():
    op.execute("-- add currency to payments (payments)")


def downgrade():
    op.execute("-- revert add currency to payments (payments)")
