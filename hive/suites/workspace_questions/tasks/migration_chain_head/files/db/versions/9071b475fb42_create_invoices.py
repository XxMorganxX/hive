"""create invoices

Revision ID: 9071b475fb42
Revises: f451a63680ae
Create Date: 2025-01-23 21:08:00
"""

from migratekit import op

revision = "9071b475fb42"
down_revision = "f451a63680ae"


def upgrade():
    op.execute("-- create invoices (invoices)")


def downgrade():
    op.execute("-- revert create invoices (invoices)")
