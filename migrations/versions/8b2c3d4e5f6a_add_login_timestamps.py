"""add login timestamps

Revision ID: 8b2c3d4e5f6a
Revises: 67938a21ad74
Create Date: 2026-12-23 14:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = "8b2c3d4e5f6a"
down_revision = "67938a21ad74"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("last_login_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("previous_login_at", sa.DateTime(), nullable=True)
        )


def downgrade():
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("previous_login_at")
        batch_op.drop_column("last_login_at")
