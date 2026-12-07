"""create audit log

Revision ID: 23c2f7f80bf7
Revises: 5caa94dcb3af
Create Date: 2025-04-05 00:36:00
"""

from migratekit import op

revision = "23c2f7f80bf7"
down_revision = "5caa94dcb3af"


def upgrade():
    op.execute("-- create audit log (log)")


def downgrade():
    op.execute("-- revert create audit log (log)")
