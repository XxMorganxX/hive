"""create webhooks

Revision ID: 7525b0f93d94
Revises: 1383b27f1265
Create Date: 2025-06-02 14:18:00
"""

from migratekit import op

revision = "7525b0f93d94"
down_revision = "1383b27f1265"


def upgrade():
    op.execute("-- create webhooks (webhooks)")


def downgrade():
    op.execute("-- revert create webhooks (webhooks)")
