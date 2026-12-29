"""OCR review fields on pages, status detail on resources, concept metadata on practice questions

Revision ID: 7a2e4c1b9d05
Revises: 61c10cdf54e3
Create Date: 2026-12-22

Additive and nullable only: existing rows keep their data.
"""
import sqlalchemy as sa
from alembic import op

revision = "7a2e4c1b9d05"
down_revision = "61c10cdf54e3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("resources", sa.Column("status_detail", sa.Text(), nullable=True))
    op.add_column("document_pages", sa.Column("content_type", sa.String(length=20), nullable=True))
    op.add_column("document_pages", sa.Column("lines", sa.JSON(), nullable=True))
    op.add_column("document_pages", sa.Column("original_text", sa.Text(), nullable=True))
    op.add_column("document_pages", sa.Column("error", sa.Text(), nullable=True))
    op.add_column("practice_questions", sa.Column("meta", sa.JSON(), nullable=True))
    op.add_column("document_pages", sa.Column("blocks", sa.JSON(), nullable=True))
    op.add_column("document_pages", sa.Column("ocr_meta", sa.JSON(), nullable=True))
    op.add_column("document_chunks", sa.Column("concepts", sa.JSON(), nullable=True))
    op.add_column("document_chunks", sa.Column("structure", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("document_chunks", "structure")
    op.drop_column("document_chunks", "concepts")
    op.drop_column("document_pages", "ocr_meta")
    op.drop_column("document_pages", "blocks")
    op.drop_column("practice_questions", "meta")
    op.drop_column("document_pages", "error")
    op.drop_column("document_pages", "original_text")
    op.drop_column("document_pages", "lines")
    op.drop_column("document_pages", "content_type")
    op.drop_column("resources", "status_detail")
