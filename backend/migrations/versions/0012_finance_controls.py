"""Payment financial records: journals, refunds, disputes, settlements and operational inbox.

Revision ID: 0012_finance_controls
Revises: 0011_payment_reliability
"""
from alembic import op
import sqlalchemy as sa

revision = "0012_finance_controls"
down_revision = "0011_payment_reliability"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    known = set(sa.inspect(bind).get_table_names())
    if "finance_journals" not in known:
        op.create_table(
            "finance_journals",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("source_type",sa.String(24),nullable=False),
            sa.Column("source_id",sa.String(128),nullable=False),
            sa.Column("payment_order_id",sa.String(36),sa.ForeignKey("payment_orders.id"),nullable=False),
            sa.Column("description",sa.String(160),nullable=False),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
            sa.UniqueConstraint("source_type","source_id"),
        )
        op.create_index("ix_finance_journals_payment_order_id","finance_journals",["payment_order_id"])
    if "finance_postings" not in known:
        op.create_table(
            "finance_postings",
            sa.Column("id",sa.Integer(),primary_key=True),
            sa.Column("journal_id",sa.String(36),sa.ForeignKey("finance_journals.id"),nullable=False),
            sa.Column("account",sa.String(48),nullable=False),
            sa.Column("side",sa.String(8),nullable=False),
            sa.Column("amount_paise",sa.Integer(),nullable=False),
            sa.CheckConstraint("amount_paise > 0"),
            sa.CheckConstraint("side IN ('debit', 'credit')"),
        )
        op.create_index("ix_finance_postings_journal_id","finance_postings",["journal_id"])
    if "payment_refunds" not in known:
        op.create_table(
            "payment_refunds",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("payment_order_id",sa.String(36),sa.ForeignKey("payment_orders.id"),nullable=False),
            sa.Column("provider",sa.String(32),nullable=False),
            sa.Column("provider_refund_id",sa.String(128),nullable=True),
            sa.Column("merchant_refund_key",sa.String(80),nullable=False),
            sa.Column("amount_paise",sa.Integer(),nullable=False),
            sa.Column("status",sa.String(16),server_default="requested",nullable=False),
            sa.Column("reason",sa.String(300),nullable=False),
            sa.Column("actor_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=True),
            sa.Column("checked_at",sa.DateTime(timezone=True),nullable=True),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
            sa.UniqueConstraint("provider","provider_refund_id"),
            sa.UniqueConstraint("payment_order_id","merchant_refund_key"),
            sa.CheckConstraint("amount_paise > 0"),
            sa.CheckConstraint("status IN ('requested','pending','succeeded','failed','review')"),
        )
        op.create_index("ix_payment_refunds_payment_order_id","payment_refunds",["payment_order_id"])
    if "payment_disputes" not in known:
        op.create_table(
            "payment_disputes",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("payment_order_id",sa.String(36),sa.ForeignKey("payment_orders.id"),nullable=False),
            sa.Column("provider",sa.String(32),nullable=False),
            sa.Column("provider_dispute_id",sa.String(128),nullable=False),
            sa.Column("status",sa.String(30),nullable=False),
            sa.Column("amount_paise",sa.Integer(),nullable=False),
            sa.Column("evidence_note",sa.String(400),nullable=False),
            sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
            sa.UniqueConstraint("provider","provider_dispute_id"),
        )
        op.create_index("ix_payment_disputes_payment_order_id","payment_disputes",["payment_order_id"])
    if "settlement_entries" not in known:
        op.create_table(
            "settlement_entries",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("provider",sa.String(32),nullable=False),
            sa.Column("external_reference",sa.String(128),nullable=False),
            sa.Column("entry_type",sa.String(20),nullable=False),
            sa.Column("payment_order_id",sa.String(36),sa.ForeignKey("payment_orders.id"),nullable=True),
            sa.Column("gross_paise",sa.Integer(),nullable=False),
            sa.Column("fee_paise",sa.Integer(),nullable=False),
            sa.Column("tax_paise",sa.Integer(),nullable=False),
            sa.Column("net_paise",sa.Integer(),nullable=False),
            sa.Column("settlement_reference",sa.String(128),nullable=True),
            sa.Column("review_status",sa.String(16),server_default="unmatched",nullable=False),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
            sa.UniqueConstraint("provider","external_reference","entry_type"),
        )
    if "payment_audit" not in known:
        op.create_table(
            "payment_audit",
            sa.Column("id",sa.Integer(),primary_key=True),
            sa.Column("payment_order_id",sa.String(36),sa.ForeignKey("payment_orders.id"),nullable=True),
            sa.Column("actor_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=True),
            sa.Column("action",sa.String(64),nullable=False),
            sa.Column("details",sa.JSON(),nullable=False),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        )
        op.create_index("ix_payment_audit_payment_order_id","payment_audit",["payment_order_id"])
    if "payment_outbox" not in known:
        op.create_table(
            "payment_outbox",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("event_key",sa.String(140),nullable=False,unique=True),
            sa.Column("topic",sa.String(50),nullable=False),
            sa.Column("payload",sa.JSON(),nullable=False),
            sa.Column("status",sa.String(16),server_default="pending",nullable=False),
            sa.Column("attempts",sa.Integer(),server_default="0",nullable=False),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        )
    if "payment_alerts" not in known:
        op.create_table(
            "payment_alerts",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("alert_key",sa.String(140),nullable=False,unique=True),
            sa.Column("severity",sa.String(12),nullable=False),
            sa.Column("message",sa.String(300),nullable=False),
            sa.Column("status",sa.String(16),server_default="open",nullable=False),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
            sa.Column("resolved_at",sa.DateTime(timezone=True),nullable=True),
        )
    if "payment_support_cases" not in known:
        op.create_table(
            "payment_support_cases",
            sa.Column("id",sa.String(36),primary_key=True),
            sa.Column("payment_order_id",sa.String(36),sa.ForeignKey("payment_orders.id"),nullable=False),
            sa.Column("student_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
            sa.Column("description",sa.String(500),nullable=False),
            sa.Column("status",sa.String(16),server_default="open",nullable=False),
            sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        )
        op.create_index("ix_payment_support_cases_payment_order_id","payment_support_cases",["payment_order_id"])


def downgrade():
    raise RuntimeError("Financial journal, audit, support and refund records must not be dropped automatically.")
