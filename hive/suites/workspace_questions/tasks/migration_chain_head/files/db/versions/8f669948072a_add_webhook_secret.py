"""add webhook secret

Revision ID: 8f669948072a
Revises: 7525b0f93d94
Create Date: 2025-06-12 23:32:00
"""

from migratekit import op

revision = "8f669948072a"
down_revision = "7525b0f93d94"


def upgrade():
    op.execute("-- add webhook secret (secret)")


def downgrade():
    op.execute("-- revert add webhook secret (secret)")
