"""rename customer to account

Revision ID: d55aacfecac3
Revises: 044d62fc3266
Create Date: 2025-08-29 18:02:00
"""

from migratekit import op

revision = "d55aacfecac3"
down_revision = "044d62fc3266"


def upgrade():
    op.execute("-- rename customer to account (account)")


def downgrade():
    op.execute("-- revert rename customer to account (account)")
