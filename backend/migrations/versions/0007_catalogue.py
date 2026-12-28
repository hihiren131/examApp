"""Add category, course and free enrolment tables; preserve all exam data."""
from alembic import op
import sqlalchemy as sa

revision = "0007_catalogue"
down_revision = "0006_auth_security"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind()
    def missing(name):
        return not sa.inspect(bind).has_table(name)
    if missing("exam_categories"):
        op.create_table("exam_categories", sa.Column("id", sa.Integer(), primary_key=True),
                        sa.Column("name", sa.String(100), nullable=False),
                        sa.Column("name_key", sa.String(200), nullable=False, unique=True),
                        sa.Column("description", sa.Text(), nullable=False))
    if missing("exam_category_links"):
        op.create_table("exam_category_links",
                        sa.Column("exam_id", sa.Integer(), sa.ForeignKey("exams.id"), primary_key=True),
                        sa.Column("category_id", sa.Integer(), sa.ForeignKey("exam_categories.id"), nullable=False))
        op.create_index("ix_exam_category_links_category_id", "exam_category_links", ["category_id"])
    if missing("courses"):
        op.create_table("courses", sa.Column("id", sa.Integer(), primary_key=True),
                        sa.Column("category_id", sa.Integer(), sa.ForeignKey("exam_categories.id"), nullable=False),
                        sa.Column("title", sa.String(200), nullable=False),
                        sa.Column("description", sa.Text(), nullable=False),
                        sa.Column("access_type", sa.String(8), nullable=False),
                        sa.Column("published", sa.Boolean(), nullable=False),
                        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
                        sa.CheckConstraint("access_type IN ('free', 'paid')"))
        op.create_index("ix_courses_category_id", "courses", ["category_id"])
    if missing("course_exams"):
        op.create_table("course_exams",
                        sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id"), primary_key=True),
                        sa.Column("exam_id", sa.Integer(), sa.ForeignKey("exams.id"), primary_key=True),
                        sa.Column("position", sa.Integer(), nullable=False),
                        sa.UniqueConstraint("course_id", "position"), sa.CheckConstraint("position > 0"))
    if missing("enrollments"):
        op.create_table("enrollments",
                        sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id"), primary_key=True),
                        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
                        sa.Column("enrolled_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
        op.create_index("ix_enrollments_student_id", "enrollments", ["student_id"])
    table = sa.table("exam_categories", sa.column("id", sa.Integer()), sa.column("name", sa.String()),
                     sa.column("name_key", sa.String()), sa.column("description", sa.Text()))
    for name in ("GPSC", "GSSSB", "Police and PSI", "TET and TAT", "Banking", "Railway"):
        if bind.scalar(sa.select(table.c.id).where(table.c.name_key == name.casefold())) is None:
            bind.execute(table.insert().values(name=name, name_key=name.casefold(), description=""))

def downgrade():
    raise RuntimeError("Course enrolment data must not be discarded. Restore a verified backup instead.")
