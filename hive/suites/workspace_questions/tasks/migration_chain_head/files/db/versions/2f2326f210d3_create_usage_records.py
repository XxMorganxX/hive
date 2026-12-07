"""create usage records

Revision ID: 2f2326f210d3
Revises: 778ecdc0554b
Create Date: 2025-11-17 09:29:00
"""

from migratekit import op

revision = "2f2326f210d3"
down_revision = "778ecdc0554b"


def upgrade():
    op.execute("-- create usage records (records)")


def downgrade():
    op.execute("-- revert create usage records (records)")
