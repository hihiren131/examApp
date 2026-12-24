"""Add extensible exam types and preserve numbered retakes.

Revision ID: 0004_exam_types_and_retakes
Revises: 0003_exam_languages
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_exam_types_and_retakes"
down_revision = "0003_exam_languages"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("exam_types"):
        op.create_table("exam_types",
            sa.Column("code", sa.String(32), primary_key=True),
            sa.Column("name", sa.String(80), nullable=False, unique=True),
            sa.Column("allows_retakes", sa.Boolean(), nullable=False),
            sa.Column("requires_access", sa.Boolean(), nullable=False))
    types = sa.table("exam_types",
        sa.column("code", sa.String(32)), sa.column("name", sa.String(80)),
        sa.column("allows_retakes", sa.Boolean()), sa.column("requires_access", sa.Boolean()))
    for code, name, retakes, access in [
        ("free", "Free", True, False),
        ("paid", "Paid", False, True),
    ]:
        if bind.scalar(sa.select(types.c.code).where(types.c.code == code)) is None:
            bind.execute(types.insert().values(
                code=code, name=name, allows_retakes=retakes, requires_access=access))

    inspector = sa.inspect(bind)
    if "exam_type_code" not in {c["name"] for c in inspector.get_columns("exams")}:
        with op.batch_alter_table("exams") as batch:
            batch.add_column(sa.Column("exam_type_code", sa.String(32), nullable=False, server_default="free"))
            batch.create_foreign_key("fk_exams_exam_type", "exam_types", ["exam_type_code"], ["code"])

    inspector = sa.inspect(bind)
    fields = {c["name"] for c in inspector.get_columns("exam_attempts")}
    existing_uniques = {c["name"] for c in inspector.get_unique_constraints("exam_attempts")}
    if "attempt_number" not in fields or "one_attempt_per_student_exam" in existing_uniques:
        with op.batch_alter_table("exam_attempts") as batch:
            if "attempt_number" not in fields:
                batch.add_column(sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"))
            if "one_attempt_per_student_exam" in existing_uniques:
                batch.drop_constraint("one_attempt_per_student_exam", type_="unique")
            if "unique_exam_attempt_number" not in existing_uniques:
                batch.create_unique_constraint("unique_exam_attempt_number", ["exam_id", "student_id", "attempt_number"])

    indexes = {i["name"] for i in sa.inspect(bind).get_indexes("exam_attempts")}
    if "one_active_attempt_per_student_exam" not in indexes:
        op.create_index("one_active_attempt_per_student_exam", "exam_attempts",
                        ["exam_id", "student_id"], unique=True,
                        postgresql_where=sa.text("status = 'in_progress'"),
                        sqlite_where=sa.text("status = 'in_progress'"))


def downgrade():
    raise RuntimeError("Exam attempt history must not be discarded. Restore a database backup instead.")
