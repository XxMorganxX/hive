"""create users table

Revision ID: fd195f9eb822
Revises: 
Create Date: 2025-01-10 13:49:00
"""

from migratekit import op

revision = "fd195f9eb822"
down_revision = None


def upgrade():
    op.execute("-- create users table (table)")


def downgrade():
    op.execute("-- revert create users table (table)")
