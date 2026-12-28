"""Configurable OTP and CAPTCHA, email verification, and auth counters."""
from alembic import op
import sqlalchemy as sa

revision = "0006_auth_security"
down_revision = "0005_student_signup"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    fields = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "email_verified_at" not in fields:
        op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    if "session_version" not in fields:
        op.add_column("users", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))
    if not sa.inspect(bind).has_table("security_settings"):
        op.create_table("security_settings", sa.Column("id", sa.Integer(), primary_key=True),
                        sa.Column("enable_otp", sa.Boolean(), nullable=False, server_default="false"),
                        sa.Column("enable_captcha", sa.Boolean(), nullable=False, server_default="false"))
    settings = sa.table("security_settings", sa.column("id", sa.Integer()),
                        sa.column("enable_otp", sa.Boolean()), sa.column("enable_captcha", sa.Boolean()))
    if bind.scalar(sa.select(settings.c.id).where(settings.c.id == 1)) is None:
        bind.execute(settings.insert().values(id=1, enable_otp=False, enable_captcha=False))
    if not sa.inspect(bind).has_table("email_challenges"):
        op.create_table("email_challenges", sa.Column("key", sa.String(64), primary_key=True),
                        sa.Column("digest", sa.String(64), nullable=False),
                        sa.Column("expires_at", sa.Integer(), nullable=False),
                        sa.Column("sent_at", sa.Integer(), nullable=False),
                        sa.Column("attempts", sa.Integer(), nullable=False))
        op.create_index("ix_email_challenges_expires_at", "email_challenges", ["expires_at"])
    if not sa.inspect(bind).has_table("auth_rate_buckets"):
        op.create_table("auth_rate_buckets", sa.Column("key", sa.String(64), primary_key=True),
                        sa.Column("count", sa.Integer(), nullable=False),
                        sa.Column("expires_at", sa.Integer(), nullable=False))
        op.create_index("ix_auth_rate_buckets_expires_at", "auth_rate_buckets", ["expires_at"])


def downgrade():
    raise RuntimeError("Security metadata must not be discarded. Restore a verified backup instead.")
