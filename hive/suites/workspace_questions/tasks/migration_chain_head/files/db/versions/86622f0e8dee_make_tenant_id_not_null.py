"""make tenant id not null

Revision ID: 86622f0e8dee
Revises: f6d60fea74f0
Create Date: 2025-05-05 17:54:00
"""

from migratekit import op

revision = "86622f0e8dee"
down_revision = "f6d60fea74f0"


def upgrade():
    op.execute("-- make tenant id not null (null)")


def downgrade():
    op.execute("-- revert make tenant id not null (null)")
