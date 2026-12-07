"""create api keys

Revision ID: 2a9660438326
Revises: 86622f0e8dee
Create Date: 2025-05-16 00:42:00
"""

from migratekit import op

revision = "2a9660438326"
down_revision = "86622f0e8dee"


def upgrade():
    op.execute("-- create api keys (keys)")


def downgrade():
    op.execute("-- revert create api keys (keys)")
