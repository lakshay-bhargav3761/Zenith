"""Practice settings and results of each revision

Revision ID: c58f0a9d3e61
Revises: b41e6d2f8a37
Create Date: 2026-12-27

Additive only: nullable columns.
"""
import sqlalchemy as sa
from alembic import op

revision = "c58f0a9d3e61"
down_revision = "b41e6d2f8a37"
branch_labels = None
depends_on = None

COLUMNS = [("question_count", sa.Integer), ("difficulty", lambda: sa.String(10)), ("time_limit_minutes", sa.Integer),
           ("priority", lambda: sa.String(10)), ("session_id", lambda: sa.String(36)), ("result", sa.JSON)]


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("revision_tasks", sa.Column(name, kind(), nullable=True))
    op.add_column("preferences", sa.Column("revision_default_count", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("preferences", "revision_default_count")
    for name, _ in reversed(COLUMNS):
        op.drop_column("revision_tasks", name)
