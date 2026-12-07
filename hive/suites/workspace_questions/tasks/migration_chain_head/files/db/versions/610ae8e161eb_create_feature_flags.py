"""create feature flags

Revision ID: 610ae8e161eb
Revises: e124bb06a611
Create Date: 2025-09-30 15:39:00
"""

from migratekit import op

revision = "610ae8e161eb"
down_revision = "e124bb06a611"


def upgrade():
    op.execute("-- create feature flags (flags)")


def downgrade():
    op.execute("-- revert create feature flags (flags)")
