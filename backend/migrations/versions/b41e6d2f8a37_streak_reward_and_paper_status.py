"""Study streak reward and the student's status for each previous-year paper

Revision ID: b41e6d2f8a37
Revises: 9c3d5f7a1e24
Create Date: 2026-12-23

Additive only: two nullable profile columns and one new table.
"""
import sqlalchemy as sa
from alembic import op

revision = "b41e6d2f8a37"
down_revision = "9c3d5f7a1e24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("profiles", sa.Column("streak_reward_at", sa.DateTime(), nullable=True))
    op.add_column("profiles", sa.Column("streak_reward_seen_at", sa.DateTime(), nullable=True))
    op.create_table(
        "pyq_paper_status",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("slot_number", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("pyq_paper_status")
    op.drop_column("profiles", "streak_reward_seen_at")
    op.drop_column("profiles", "streak_reward_at")
