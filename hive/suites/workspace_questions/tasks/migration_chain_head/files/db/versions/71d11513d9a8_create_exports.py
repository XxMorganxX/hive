"""create exports

Revision ID: 71d11513d9a8
Revises: e87aa2afa871
Create Date: 2025-09-11 03:22:00
"""

from migratekit import op

revision = "71d11513d9a8"
down_revision = "e87aa2afa871"


def upgrade():
    op.execute("-- create exports (exports)")


def downgrade():
    op.execute("-- revert create exports (exports)")
