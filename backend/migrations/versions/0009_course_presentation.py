"""Add optional set marketing metadata and normalized cover storage.

Revision ID: 0009_course_presentation
Revises: 0008_gujarat_papers
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_course_presentation"
down_revision = "0008_gujarat_papers"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "course_presentations" not in tables:
        op.create_table(
            "course_presentations",
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("price_paise", sa.Integer(), nullable=True),
            sa.Column("sale_price_paise", sa.Integer(), nullable=True),
            sa.Column("tags", sa.JSON(), nullable=False),
            sa.Column("highlights", sa.JSON(), nullable=False),
            sa.CheckConstraint("price_paise IS NULL OR (price_paise > 0 AND price_paise <= 10000000)"),
            sa.CheckConstraint("sale_price_paise IS NULL OR (price_paise IS NOT NULL AND sale_price_paise > 0 AND sale_price_paise < price_paise)"),
        )
    if "course_covers" not in tables:
        op.create_table(
            "course_covers",
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("image", sa.LargeBinary(), nullable=False),
        )


def downgrade():
    raise RuntimeError("Exam set presentation data must not be discarded. Restore a verified backup instead.")
