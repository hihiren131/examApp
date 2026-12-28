"""Add nullable signup profile fields without rewriting existing users.

Revision ID: 0005_student_signup
Revises: 0004_exam_types_and_retakes
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_student_signup"
down_revision = "0004_exam_types_and_retakes"
branch_labels = None
depends_on = None


def upgrade():
    fields = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("users")}
    # Also support adopting a database initialized from the latest SQL snapshot.
    for name, length in (("name", 120), ("phone", 16), ("country", 2), ("state", 8)):
        if name not in fields:
            op.add_column("users", sa.Column(name, sa.String(length), nullable=True))


def downgrade():
    raise RuntimeError("Signup profile data must not be discarded. Restore a verified backup instead.")
