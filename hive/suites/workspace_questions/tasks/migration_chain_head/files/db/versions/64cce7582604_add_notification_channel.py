"""add notification channel

Revision ID: 64cce7582604
Revises: 069a6e353d17
Create Date: 2025-10-21 17:50:00
"""

from migratekit import op

revision = "64cce7582604"
down_revision = "069a6e353d17"


def upgrade():
    op.execute("-- add notification channel (channel)")


def downgrade():
    op.execute("-- revert add notification channel (channel)")
