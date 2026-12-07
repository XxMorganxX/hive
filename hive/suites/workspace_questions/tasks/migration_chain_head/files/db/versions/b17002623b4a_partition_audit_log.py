"""partition audit log

Revision ID: b17002623b4a
Revises: 23c2f7f80bf7
Create Date: 2025-04-12 00:51:00
"""

from migratekit import op

revision = "b17002623b4a"
down_revision = "23c2f7f80bf7"


def upgrade():
    op.execute("-- partition audit log (log)")


def downgrade():
    op.execute("-- revert partition audit log (log)")
