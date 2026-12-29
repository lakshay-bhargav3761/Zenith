"""Focus Mode: marks the student's active practice session

Revision ID: 9c3d5f7a1e24
Revises: 7a2e4c1b9d05
Create Date: 2026-12-23

Additive and nullable only: existing sessions keep their data and are not locked.
"""
import sqlalchemy as sa
from alembic import op

revision = "9c3d5f7a1e24"
down_revision = "7a2e4c1b9d05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("practice_sessions", sa.Column("focus_at", sa.DateTime(), nullable=True))
    op.add_column("practice_sessions", sa.Column("position", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("practice_sessions", "position")
    op.drop_column("practice_sessions", "focus_at")
