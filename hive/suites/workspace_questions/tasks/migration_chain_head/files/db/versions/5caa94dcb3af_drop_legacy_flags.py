"""drop legacy flags

Revision ID: 5caa94dcb3af
Revises: a35cdf262a97
Create Date: 2025-03-23 22:14:00
"""

from migratekit import op

revision = "5caa94dcb3af"
down_revision = "a35cdf262a97"


def upgrade():
    op.execute("-- drop legacy flags (flags)")


def downgrade():
    op.execute("-- revert drop legacy flags (flags)")
