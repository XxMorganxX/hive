"""add account owner

Revision ID: e87aa2afa871
Revises: d55aacfecac3
Create Date: 2025-09-01 21:37:00
"""

from migratekit import op

revision = "e87aa2afa871"
down_revision = "d55aacfecac3"


def upgrade():
    op.execute("-- add account owner (owner)")


def downgrade():
    op.execute("-- revert add account owner (owner)")
