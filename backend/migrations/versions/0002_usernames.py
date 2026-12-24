"""Add unique optional usernames without changing existing accounts."""
from alembic import op
import sqlalchemy as sa

revision = "0002_usernames"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "username" not in {c["name"] for c in sa.inspect(bind).get_columns("users")}:
        op.add_column("users", sa.Column("username", sa.String(64), nullable=True))
    if "ix_users_username" not in {i["name"] for i in sa.inspect(bind).get_indexes("users")}:
        op.create_index("ix_users_username", "users", ["username"], unique=True)


def downgrade():
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "username")
