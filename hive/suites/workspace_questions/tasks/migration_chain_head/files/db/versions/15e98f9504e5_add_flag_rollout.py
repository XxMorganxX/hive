"""add flag rollout

Revision ID: 15e98f9504e5
Revises: 610ae8e161eb
Create Date: 2025-10-07 15:58:00
"""

from migratekit import op

revision = "15e98f9504e5"
down_revision = "610ae8e161eb"


def upgrade():
    op.execute("-- add flag rollout (rollout)")


def downgrade():
    op.execute("-- revert add flag rollout (rollout)")
