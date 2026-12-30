"""Provider-independent payment settings, payment orders and existing-enrollment entitlements.

Revision ID: 0010_payments
Revises: 0009_course_presentation
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_payments"
down_revision = "0009_course_presentation"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("payment_settings"):
        op.create_table(
            "payment_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("is_payment_enabled", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("provider", sa.String(32), nullable=False, server_default="razorpay"),
        )
    if not inspector.has_table("payment_orders"):
        op.create_table(
            "payment_orders",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id"), nullable=False),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("provider_order_id", sa.String(128), nullable=True),
            sa.Column("provider_payment_id", sa.String(128), nullable=True),
            sa.Column("amount_paise", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
            sa.Column("status", sa.String(16), nullable=False, server_default="initiated"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("amount_paise > 0"),
            sa.CheckConstraint("status IN ('initiated', 'pending', 'paid')"),
            sa.UniqueConstraint("provider", "provider_order_id"),
            sa.UniqueConstraint("provider", "provider_payment_id"),
        )
        op.create_index("ix_payment_orders_student_id", "payment_orders", ["student_id"])
        op.create_index("ix_payment_orders_course_id", "payment_orders", ["course_id"])
    settings = sa.table("payment_settings", sa.column("id", sa.Integer()),
                        sa.column("is_payment_enabled", sa.Boolean()),
                        sa.column("provider", sa.String()))
    if bind.scalar(sa.select(settings.c.id).where(settings.c.id == 1)) is None:
        bind.execute(settings.insert().values(id=1, is_payment_enabled=False, provider="razorpay"))


def downgrade():
    raise RuntimeError("Payment records and entitlements must never be dropped automatically.")
