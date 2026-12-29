"""Built-in VARC library

Revision ID: d7b2e8c41f90
Revises: c58f0a9d3e61
Create Date: 2026-12-27

Additive only: two new tables. The content is loaded when the API starts.
"""
import sqlalchemy as sa
from alembic import op

revision = "d7b2e8c41f90"
down_revision = "c58f0a9d3e61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "varc_passages",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("slug", sa.String(60), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False), sa.Column("area", sa.String(20), nullable=False),
        sa.Column("difficulty", sa.String(10), nullable=False), sa.Column("text", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False), sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(200), nullable=False), sa.Column("licence", sa.String(200), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False), sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_varc_passages_area", "varc_passages", ["area"])
    op.create_index("ix_varc_passages_difficulty", "varc_passages", ["difficulty"])
    op.create_table(
        "varc_items",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("slug", sa.String(90), nullable=False, unique=True),
        sa.Column("passage_id", sa.String(36), sa.ForeignKey("varc_passages.id", ondelete="CASCADE"), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False), sa.Column("topic_code", sa.String(60), nullable=False),
        sa.Column("area", sa.String(20), nullable=False), sa.Column("difficulty", sa.String(10), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False), sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(200), nullable=False), sa.Column("licence", sa.String(200), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False), sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_varc_items_passage_id", "varc_items", ["passage_id"])
    op.create_index("ix_varc_items_topic_code", "varc_items", ["topic_code"])
    op.create_index("ix_varc_items_difficulty", "varc_items", ["difficulty"])


def downgrade() -> None:
    op.drop_table("varc_items")
    op.drop_table("varc_passages")
