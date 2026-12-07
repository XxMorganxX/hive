"""create payments

Revision ID: f7ca2e5c1eb6
Revises: 9e8f06a45f24
Create Date: 2025-02-08 09:11:00
"""

from migratekit import op

revision = "f7ca2e5c1eb6"
down_revision = "9e8f06a45f24"


def upgrade():
    op.execute("-- create payments (payments)")


def downgrade():
    op.execute("-- revert create payments (payments)")
