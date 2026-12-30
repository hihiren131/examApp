"""Harden checkout for idempotency, state transitions and webhook reconciliation.

Revision ID: 0011_payment_reliability
Revises: 0010_payments
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_payment_reliability"
down_revision = "0010_payments"
branch_labels = None
depends_on = None

STATE_CHECK = "status IN ('initiated', 'pending', 'paid', 'failed', 'expired', 'review')"


def upgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("payment_orders")}
    if dialect == "sqlite" and not {"request_key", "attempt_count", "next_check_at", "updated_at"}.issubset(columns):
        # Existing SQLite migrations contain unnamed CHECK constraints.
        # Batch reconstruction replaces the legacy status constraint.
        with op.batch_alter_table("payment_orders", recreate="always", table_args=[
            sa.CheckConstraint("amount_paise > 0"),
            sa.CheckConstraint(STATE_CHECK, name="payment_orders_state_check"),
        ]) as batch:
            if "request_key" not in columns:
                batch.add_column(sa.Column("request_key", sa.String(80), nullable=True))
            if "attempt_count" not in columns:
                batch.add_column(sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
            if "next_check_at" not in columns:
                batch.add_column(sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True))
            if "updated_at" not in columns:
                batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
            batch.create_unique_constraint("uq_payment_orders_student_request_key", ["student_id", "request_key"])
    elif dialect != "sqlite":
        for c in inspector.get_check_constraints("payment_orders"):
            if "status" in (c.get("sqltext") or "").lower():
                op.drop_constraint(c["name"], "payment_orders", type_="check")
        op.create_check_constraint("payment_orders_state_check", "payment_orders", STATE_CHECK)
        if "request_key" not in columns:
            op.add_column("payment_orders", sa.Column("request_key", sa.String(80), nullable=True))
        if "attempt_count" not in columns:
            op.add_column("payment_orders", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
        if "next_check_at" not in columns:
            op.add_column("payment_orders", sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True))
        if "updated_at" not in columns:
            op.add_column("payment_orders", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    current_indexes = {i["name"] for i in sa.inspect(bind).get_indexes("payment_orders")}
    current_uniques = {c["name"] for c in sa.inspect(bind).get_unique_constraints("payment_orders")}
    if dialect != "sqlite" and "uq_payment_orders_student_request_key" not in current_uniques:
        op.create_unique_constraint("uq_payment_orders_student_request_key", "payment_orders", ["student_id", "request_key"])
    elif dialect == "sqlite" and "uq_payment_orders_student_request_key" not in current_uniques:
        with op.batch_alter_table("payment_orders", recreate="always") as batch:
            batch.create_unique_constraint("uq_payment_orders_student_request_key", ["student_id", "request_key"])
    if "ix_payment_orders_due" not in current_indexes:
        op.create_index("ix_payment_orders_due", "payment_orders", ["next_check_at"])
    if not sa.inspect(bind).has_table("payment_webhook_events"):
        op.create_table(
        "payment_webhook_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("event_key", sa.String(128), nullable=False),
        sa.Column("provider_order_id", sa.String(128), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="received"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("provider", "event_key"),
        sa.CheckConstraint("status IN ('received', 'processed', 'ignored')"),
    )
    if "ix_payment_webhooks_due" not in {i["name"] for i in sa.inspect(bind).get_indexes("payment_webhook_events")}:
        op.create_index("ix_payment_webhooks_due", "payment_webhook_events", ["next_attempt_at"])
    if not sa.inspect(bind).has_table("payment_transitions"):
        op.create_table(
        "payment_transitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.String(36), sa.ForeignKey("payment_orders.id"), nullable=False),
        sa.Column("previous_status", sa.String(16), nullable=False),
        sa.Column("new_status", sa.String(16), nullable=False),
        sa.Column("cause", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    if "ix_payment_transitions_order_id" not in {i["name"] for i in sa.inspect(bind).get_indexes("payment_transitions")}:
        op.create_index("ix_payment_transitions_order_id", "payment_transitions", ["order_id"])


def downgrade():
    raise RuntimeError("Payment event and transition history must not be discarded automatically.")
