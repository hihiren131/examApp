"""Baseline for fresh databases and known pre-Alembic examApp releases.

Revision ID: 0001_initial_schema
Revises: None

Frozen schema definitions are intentional: future model changes must not
alter what this historical migration creates.
"""
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

SUBJECTS = (
    ("maths", "Maths"),
    ("history", "History (with special reference to Gujarat)"),
    ("heritage", "Cultural Heritage (India & Gujarat)"),
    ("polity", "Indian Polity, Constitution, Social Justice & International Relations"),
    ("reasoning", "Reasoning & General Mental Ability"),
    ("economy", "Indian & Gujarat Economy and Planning"),
    ("geography", "Geography (Physical, Indian, and Gujarat)"),
    ("science", "Science, Technology & Environment"),
    ("current-events", "Current Events"),
)


def frozen_schema():
    m = sa.MetaData()
    sa.Table("users", m,
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True, index=True),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="student"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('admin', 'teacher', 'student')", name="users_valid_role"))
    sa.Table("subjects", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(80), nullable=False, unique=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("name_key", sa.String(300), nullable=False, unique=True),
        sa.Column("description", sa.Text, nullable=False))
    sa.Table("exams", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(80), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("duration_minutes", sa.Integer, nullable=False),
        sa.Column("published", sa.Boolean, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_by_id", sa.Integer, sa.ForeignKey("users.id")),
        sa.CheckConstraint("duration_minutes > 0", name="exam_positive_duration"))
    sa.Table("exam_sections", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("exam_id", sa.Integer, sa.ForeignKey("exams.id"), nullable=False, index=True),
        sa.Column("subject_id", sa.Integer, sa.ForeignKey("subjects.id"), nullable=False, index=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.UniqueConstraint("exam_id", "position"), sa.CheckConstraint("position > 0"))
    sa.Table("exam_questions", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("section_id", sa.Integer, sa.ForeignKey("exam_sections.id"), nullable=False, index=True),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("prompt", sa.Text, nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("positive_marks", sa.Numeric(10,2), nullable=False),
        sa.Column("negative_marks", sa.Numeric(10,2), nullable=False),
        sa.Column("explanation", sa.Text, nullable=False),
        sa.UniqueConstraint("section_id", "position"), sa.CheckConstraint("position > 0"),
        sa.CheckConstraint("kind IN ('single', 'multiple')"),
        sa.CheckConstraint("positive_marks > 0 AND negative_marks >= 0"))
    sa.Table("exam_question_options", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("exam_questions.id"), nullable=False, index=True),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("is_correct", sa.Boolean, nullable=False),
        sa.UniqueConstraint("question_id", "position"), sa.CheckConstraint("position > 0"))
    sa.Table("exam_attempts", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("exam_id", sa.Integer, sa.ForeignKey("exams.id"), nullable=False, index=True),
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("current_question_id", sa.Integer, sa.ForeignKey("exam_questions.id"), nullable=False),
        sa.Column("score", sa.Numeric(12,2)),
        sa.UniqueConstraint("exam_id", "student_id", name="one_attempt_per_student_exam"),
        sa.CheckConstraint("status IN ('in_progress', 'submitted', 'expired')"))
    sa.Table("exam_responses", m,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("attempt_id", sa.Integer, sa.ForeignKey("exam_attempts.id"), nullable=False, index=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("exam_questions.id"), nullable=False),
        sa.Column("visited", sa.Boolean, nullable=False),
        sa.Column("marked_for_review", sa.Boolean, nullable=False),
        sa.Column("outcome", sa.String(16)),
        sa.Column("awarded_marks", sa.Numeric(10,2)),
        sa.UniqueConstraint("attempt_id", "question_id"),
        sa.CheckConstraint("outcome IS NULL OR outcome IN ('correct', 'incorrect', 'unattempted')"))
    sa.Table("exam_response_selections", m,
        sa.Column("response_id", sa.Integer, sa.ForeignKey("exam_responses.id"), primary_key=True),
        sa.Column("option_id", sa.Integer, sa.ForeignKey("exam_question_options.id"), primary_key=True))
    return m


def key(name):
    return " ".join(name.split()).casefold()


def upgrade():
    bind = op.get_bind()
    metadata = frozen_schema()
    # Adopt the known unversioned schemas (including a fresh schema.sql
    # installation) without dropping or replacing existing tables.
    metadata.create_all(bind, checkfirst=True)
    columns = lambda table: {c["name"]: c for c in sa.inspect(bind).get_columns(table)}
    if "role" not in columns("users"):
        op.execute(sa.text("ALTER TABLE users ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'student' CHECK (role IN ('admin','teacher','student'))"))
    if "revision" not in columns("exams"):
        op.add_column("exams", sa.Column("revision", sa.Integer, nullable=False, server_default="1"))
    if "created_by_id" not in columns("exams"):
        op.execute(sa.text("ALTER TABLE exams ADD COLUMN created_by_id INTEGER REFERENCES users(id)"))
    if "subject_id" not in columns("exam_sections"):
        op.execute(sa.text("ALTER TABLE exam_sections ADD COLUMN subject_id INTEGER REFERENCES subjects(id)"))
        op.create_index("ix_exam_sections_subject_id", "exam_sections", ["subject_id"])

    subjects = metadata.tables["subjects"]
    for code, name in SUBJECTS:
        if bind.scalar(sa.select(subjects.c.id).where(subjects.c.code == code)) is None:
            existing = bind.scalar(sa.select(subjects.c.id).where(subjects.c.name_key == key(name)))
            if existing is not None:
                bind.execute(subjects.update().where(subjects.c.id == existing).values(code=code))
            else:
                bind.execute(subjects.insert().values(code=code, name=name, name_key=key(name), description=""))
    aliases = {"quantitative aptitude":"maths", "logical reasoning":"reasoning"}
    for section in bind.execute(sa.text("SELECT id, title FROM exam_sections WHERE subject_id IS NULL")).mappings().all():
        normalized = key(section["title"])
        condition = subjects.c.code == aliases[normalized] if normalized in aliases else subjects.c.name_key == normalized
        sid = bind.scalar(sa.select(subjects.c.id).where(condition))
        if sid is None:
            code = "legacy-" + uuid4().hex
            bind.execute(subjects.insert().values(code=code, name=section["title"], name_key=normalized,
                                                  description="Migrated from a previous exam."))
            sid = bind.scalar(sa.select(subjects.c.id).where(subjects.c.code == code))
        bind.execute(sa.text("UPDATE exam_sections SET subject_id=:sid WHERE id=:id"), {"sid":sid,"id":section["id"]})
    if bind.dialect.name == "postgresql" and columns("exam_sections")["subject_id"]["nullable"]:
        op.alter_column("exam_sections", "subject_id", existing_type=sa.Integer(), nullable=False)


def downgrade():
    raise RuntimeError("The adoption baseline cannot be downgraded safely. Restore a database backup instead.")
