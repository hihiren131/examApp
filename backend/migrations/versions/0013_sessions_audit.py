"""Durable per-login idle sessions and append-only activity audit.

Revision ID: 0013_sessions_audit
Revises: 0012_finance_controls
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_sessions_audit"
down_revision = "0012_finance_controls"
branch_labels = None
depends_on = None


def upgrade():
    known = set(sa.inspect(op.get_bind()).get_table_names())
    if "login_sessions" not in known:
        op.create_table(
            "login_sessions",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("last_activity_at", sa.BigInteger(), nullable=False),
            sa.Column("expires_at", sa.BigInteger(), nullable=False),
        )
        op.create_index("ix_login_sessions_user_id", "login_sessions", ["user_id"])
        op.create_index("ix_login_sessions_expires_at", "login_sessions", ["expires_at"])
    if "audit_trail" not in known:
        op.create_table(
            "audit_trail",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("action", sa.String(16), nullable=False),
            sa.Column("entity_type", sa.String(40), nullable=False),
            sa.Column("entity_id", sa.String(128), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("actor_id", sa.Integer(), nullable=False),
            sa.Column("actor_label", sa.String(320), nullable=False),
            sa.Column("actor_role", sa.String(16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        for field in ("action", "entity_type", "actor_id", "created_at"):
            op.create_index(f"ix_audit_trail_{field}", "audit_trail", [field])


def downgrade():
    raise RuntimeError("Non-destructive migration: audit history and session state must not be dropped.")
