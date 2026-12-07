"""drop unused indexes

Revision ID: 05c7c973d754
Revises: 64cce7582604
Create Date: 2025-10-27 21:48:00
"""

from migratekit import op

revision = "05c7c973d754"
down_revision = "64cce7582604"


def upgrade():
    op.execute("-- drop unused indexes (indexes)")


def downgrade():
    op.execute("-- revert drop unused indexes (indexes)")
