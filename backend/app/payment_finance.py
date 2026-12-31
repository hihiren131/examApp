"""Payment financial controls.

All accounting amounts use integer INR paise, no browser-supplied prices.
Never treat settlement imports or an operator note as provider verification.
"""
import hashlib
import hmac
import json
import logging
import os
from urllib.parse import quote
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func, select, and_
from sqlalchemy.orm import Mapped, Session, mapped_column

from .main import Base, User, SessionLocal, get_db, require_admin, verify_origin
from .payments import PaymentOrder, PaymentTransition, PaymentWebhookEvent, PROVIDERS, utcnow, aware, request_json
from .catalogue import Enrollment
from .exams import require_student

log = logging.getLogger(__name__)
router = APIRouter(tags=["Payment finance"])


class FinanceJournal(Base):
    __tablename__ = "finance_journals"
    __table_args__ = (UniqueConstraint("source_type","source_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payment_order_id: Mapped[str] = mapped_column(ForeignKey("payment_orders.id"), index=True)
    description: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FinancePosting(Base):
    __tablename__ = "finance_postings"
    __table_args__ = (CheckConstraint("amount_paise > 0"),
                       CheckConstraint("side IN ('debit', 'credit')"))
    id: Mapped[int] = mapped_column(Integer,primary_key=True)
    journal_id: Mapped[str] = mapped_column(ForeignKey("finance_journals.id"), index=True)
    account: Mapped[str] = mapped_column(String(48))
    side: Mapped[str] = mapped_column(String(8))
    amount_paise: Mapped[int] = mapped_column(Integer)


class PaymentRefund(Base):
    __tablename__ = "payment_refunds"
    __table_args__ = (UniqueConstraint("provider","provider_refund_id"),
                       UniqueConstraint("payment_order_id","merchant_refund_key"),
                       CheckConstraint("amount_paise > 0"),
                       CheckConstraint("status IN ('requested','pending','succeeded','failed','review')"))
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    payment_order_id: Mapped[str] = mapped_column(ForeignKey("payment_orders.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_refund_id: Mapped[str | None] = mapped_column(String(128),nullable=True)
    merchant_refund_key: Mapped[str] = mapped_column(String(80))
    amount_paise: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), server_default="requested")
    reason: Mapped[str] = mapped_column(String(300))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    checked_at: Mapped[object | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentDispute(Base):
    __tablename__ = "payment_disputes"
    __table_args__ = (UniqueConstraint("provider","provider_dispute_id"),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    payment_order_id: Mapped[str] = mapped_column(ForeignKey("payment_orders.id"),index=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_dispute_id: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(30))
    amount_paise: Mapped[int] = mapped_column(Integer)
    evidence_note: Mapped[str] = mapped_column(String(400), default="")
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SettlementEntry(Base):
    __tablename__ = "settlement_entries"
    __table_args__ = (UniqueConstraint("provider","external_reference","entry_type"),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    external_reference: Mapped[str] = mapped_column(String(128))
    entry_type: Mapped[str] = mapped_column(String(20))
    payment_order_id: Mapped[str | None] = mapped_column(ForeignKey("payment_orders.id"), nullable=True)
    gross_paise: Mapped[int] = mapped_column(Integer)
    fee_paise: Mapped[int] = mapped_column(Integer)
    tax_paise: Mapped[int] = mapped_column(Integer)
    net_paise: Mapped[int] = mapped_column(Integer)
    settlement_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_status: Mapped[str] = mapped_column(String(16), server_default="unmatched")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentAudit(Base):
    __tablename__ = "payment_audit"
    id: Mapped[int] = mapped_column(Integer,primary_key=True)
    payment_order_id: Mapped[str | None] = mapped_column(ForeignKey("payment_orders.id"),nullable=True,index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"),nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentOutbox(Base):
    __tablename__ = "payment_outbox"
    __table_args__ = (UniqueConstraint("event_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_key: Mapped[str] = mapped_column(String(140))
    topic: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentAlert(Base):
    __tablename__ = "payment_alerts"
    __table_args__ = (UniqueConstraint("alert_key"),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    alert_key: Mapped[str] = mapped_column(String(140))
    severity: Mapped[str] = mapped_column(String(12))
    message: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), server_default="open")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True),server_default=func.now())
    resolved_at: Mapped[object | None] = mapped_column(DateTime(timezone=True),nullable=True)


class PaymentSupportCase(Base):
    __tablename__ = "payment_support_cases"
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    payment_order_id: Mapped[str] = mapped_column(ForeignKey("payment_orders.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    description: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), server_default="open")
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True),server_default=func.now())


def audit(db:Session,action:str,order_id:str|None=None,actor_id:int|None=None,details:dict|None=None):
    db.add(PaymentAudit(payment_order_id=order_id,actor_id=actor_id,
                        action=action,details=details or {}))
    # Mirror human financial management changes in the general audit without
    # duplicating automated provider events or storing payment credentials.
    human_events = {
        "refund_registered": ("create", "payment_refund", "refund_id", "Recorded external refund"),
        "dispute_reported": ("create", "payment_dispute", "dispute_id", "Reported payment dispute"),
        "settlement_reported": ("create", "payment_settlement", "entry_id", "Recorded settlement evidence"),
        "support_case_opened": ("create", "payment_support", "case_id", "Opened payment support case"),
        "support_status_change": ("edit", "payment_support", "case_id", "Updated payment support case"),
        "alert_acknowledged": ("edit", "payment_alert", "alert_id", "Acknowledged financial alert"),
        "admin_reconciliation_requested": ("edit", "payment_order", None, "Requested payment reconciliation"),
        "payment_settings_changed": ("edit", "payment_settings", None, "Edited payment settings"),
    }
    if actor_id is not None and action in human_events:
        from .audit_trail import record_activity
        actor = db.get(User, actor_id)
        if actor is not None:
            operation, entity, field, label = human_events[action]
            info = details or {}
            target = info.get(field) if field else (order_id or "1")
            suffix = f' for order "{order_id}"' if order_id and target != order_id else ""
            if action == "payment_settings_changed":
                suffix = (f': is_payment_enabled {info.get("previous_enabled")} → {info.get("is_payment_enabled")}; '
                          f'provider {info.get("previous_provider")} → {info.get("provider")}')
            elif action == "support_status_change":
                suffix += f'; status {info.get("old")} → {info.get("new")}'
            record_activity(db, actor, operation, entity, target or order_id or "1",
                            f'{label} "{target or order_id or "1"}"{suffix}.')


def balance_journal(db:Session,order:PaymentOrder,kind:str,reference:str,
                    description:str,entries:list[tuple[str,str,int]]):
    if db.scalar(select(FinanceJournal.id).where(FinanceJournal.source_type==kind,
                                                  FinanceJournal.source_id==reference)):
        return
    debit=sum(amount for _,side,amount in entries if side=="debit")
    credit=sum(amount for _,side,amount in entries if side=="credit")
    if debit != credit or debit<=0 or any(a<=0 for _,_,a in entries):
        raise ValueError("Unbalanced financial journal.")
    journal=FinanceJournal(id=str(uuid4()),source_type=kind,source_id=reference,
                           payment_order_id=order.id,description=description)
    db.add(journal)
    for account,side,amount in entries:
        db.add(FinancePosting(journal_id=journal.id,account=account,side=side,amount_paise=amount))


def record_capture(db:Session,order:PaymentOrder):
    balance_journal(db,order,"capture",order.id,"Customer payment captured",[
        ("gateway_clearing","debit",order.amount_paise),
        ("exam_sales","credit",order.amount_paise)
    ])
    audit(db,"payment_captured",order.id,details={"provider":order.provider})
    emit(db,"payment.paid",order.id,{"order_id":order.id,"course_id":order.course_id})


def record_refund(db:Session,order:PaymentOrder,refund:PaymentRefund):
    balance_journal(db,order,"refund",refund.id,"Provider refund confirmed",[
        ("sales_refunds","debit",refund.amount_paise),
        ("gateway_clearing","credit",refund.amount_paise)
    ])
    audit(db,"refund_confirmed",order.id,details={"refund_id":refund.id})
    emit(db,"payment.refunded",refund.id,{"order_id":order.id,"refund_id":refund.id})


def emit(db:Session,topic:str,reference:str,payload:dict):
    key=topic+":"+reference
    if not db.scalar(select(PaymentOutbox.id).where(PaymentOutbox.event_key==key)):
        db.add(PaymentOutbox(id=str(uuid4()),event_key=key,topic=topic,payload=payload))


def alert(db:Session,key:str,message:str,severity="warning"):
    if not db.scalar(select(PaymentAlert.id).where(PaymentAlert.alert_key==key)):
        db.add(PaymentAlert(id=str(uuid4()),alert_key=key,severity=severity,message=message))


def refund_provider_state(order:PaymentOrder,refund:PaymentRefund):
    """Read-only authoritative refund status; never invent a completed refund."""
    from .payments import Razorpay,Cashfree
    adapter=PROVIDERS[order.provider]
    if isinstance(adapter,Razorpay):
        if not refund.provider_refund_id:
            return None
        result=request_json("https://api.razorpay.com/v1/refunds/"+quote(refund.provider_refund_id,safe=""),
                            headers=adapter.auth())
        if (result.get("id")!=refund.provider_refund_id or
            result.get("payment_id")!=order.provider_payment_id or
            result.get("amount")!=refund.amount_paise):
            raise HTTPException(502,"Provider refund details mismatch.")
        state=result.get("status")
        return "succeeded" if state=="processed" else "failed" if state=="failed" else "pending"
    if isinstance(adapter,Cashfree):
        result=request_json(adapter.base()+"/orders/"+order.provider_order_id+
                            "/refunds/"+refund.merchant_refund_key,headers=adapter.headers())
        if (result.get("refund_id")!=refund.merchant_refund_key or
            Decimal(str(result.get("refund_amount","-1")))*100!=refund.amount_paise):
            raise HTTPException(502,"Provider refund details mismatch.")
        state=result.get("refund_status")
        return "succeeded" if state=="SUCCESS" else "failed" if state in ("REJECTED","CANCELLED") else "pending"
    raise HTTPException(503,"Refund status adapter unavailable.")


def verify_refund(db:Session,refund:PaymentRefund):
    if refund.status in ("succeeded","failed"):
        return refund.status
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==refund.payment_order_id).with_for_update())
    if not order or order.status!="paid":
        return refund.status
    state=refund_provider_state(order,refund)
    if state and state!=refund.status:
        old=refund.status
        refund.status=state
        refund.checked_at=utcnow()
        audit(db,"refund_status_change",order.id,details={"from":old,"to":state,"refund_id":refund.id})
        if state=="succeeded":
            record_refund(db,order,refund)
        db.commit()
    return refund.status


class RefundRecord(BaseModel):
    model_config=ConfigDict(extra="forbid")
    amount_paise:int=Field(gt=0)
    provider_refund_id:str|None=Field(default=None,max_length=128)
    reference:str=Field(min_length=8,max_length=80,pattern=r"^[A-Za-z0-9_-]+$")
    reason:str=Field(min_length=8,max_length=300)


@router.post("/admin/payments/orders/{order_id}/refunds",dependencies=[Depends(verify_origin)])
def record_external_refund(order_id:str,data:RefundRecord,admin:User=Depends(require_admin),
                           db:Session=Depends(get_db)):
    """Register an operator-initiated dashboard refund; never initiate a second money movement."""
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order_id).with_for_update())
    if not order or order.status!="paid":
        raise HTTPException(409,"Only confirmed paid orders can be refunded.")
    existing=db.scalar(select(PaymentRefund).where(PaymentRefund.payment_order_id==order.id,
                    PaymentRefund.merchant_refund_key==data.reference))
    if existing:
        if (existing.amount_paise!=data.amount_paise or
            existing.provider_refund_id!=data.provider_refund_id):
            raise HTTPException(409,"Refund reference conflicts with a different amount or provider refund.")
        return {"id":existing.id,"status":existing.status}
    already=sum(x for x, in db.execute(select(PaymentRefund.amount_paise).where(
        PaymentRefund.payment_order_id==order.id,
        PaymentRefund.status.in_(("requested","pending","review","succeeded")))))
    if already+data.amount_paise>order.amount_paise:
        raise HTTPException(409,"Refund would exceed captured payment.")
    if order.provider=="razorpay" and not data.provider_refund_id:
        raise HTTPException(422,"Provide the refund reference issued by Razorpay.")
    refund=PaymentRefund(id=str(uuid4()),payment_order_id=order.id,provider=order.provider,
                         provider_refund_id=data.provider_refund_id,
                         merchant_refund_key=data.reference,amount_paise=data.amount_paise,
                         reason=data.reason,actor_id=admin.id,status="requested")
    db.add(refund)
    audit(db,"refund_registered",order.id,admin.id,{"refund_id":refund.id})
    db.commit()
    return {"id":refund.id,"status":refund.status}


@router.post("/admin/payments/refunds/{refund_id}/verify",dependencies=[Depends(verify_origin)])
def recheck_refund(refund_id:str,admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    refund=db.scalar(select(PaymentRefund).where(PaymentRefund.id==refund_id).with_for_update())
    if not refund:
        raise HTTPException(404,"Refund not found.")
    return {"id":refund.id,"status":verify_refund(db,refund)}


@router.get("/admin/payments/finance")
def finance_overview(admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    orders=list(db.scalars(select(PaymentOrder).order_by(PaymentOrder.created_at.desc()).limit(100)))
    refunds=list(db.scalars(select(PaymentRefund).order_by(PaymentRefund.created_at.desc()).limit(100)))
    disputes=list(db.scalars(select(PaymentDispute).limit(100)))
    alerts=list(db.scalars(select(PaymentAlert).where(PaymentAlert.status=="open").limit(100)))
    settlements=list(db.scalars(select(SettlementEntry).order_by(SettlementEntry.created_at.desc()).limit(100)))
    return {
        "orders":[{"id":o.id,"status":o.status,"amount_paise":o.amount_paise,
                   "provider":o.provider,"course_id":o.course_id} for o in orders],
        "refunds":[{"id":r.id,"order_id":r.payment_order_id,"status":r.status,
                    "amount_paise":r.amount_paise,"provider":r.provider} for r in refunds],
        "disputes":[{"id":d.id,"order_id":d.payment_order_id,"status":d.status,
                    "amount_paise":d.amount_paise} for d in disputes],
        "alerts":[{"id":a.id,"severity":a.severity,"message":a.message,
                   "status":a.status} for a in alerts],
        "settlements":[{"id":e.id,"provider":e.provider,"reference":e.external_reference,
                        "net_paise":e.net_paise,"status":e.review_status} for e in settlements],
    }


@router.get("/admin/payments/journals")
def financial_journals(admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    journals=list(db.scalars(select(FinanceJournal).order_by(
        FinanceJournal.created_at.desc()).limit(100)))
    result=[]
    for journal in journals:
        lines=list(db.scalars(select(FinancePosting).where(
            FinancePosting.journal_id==journal.id).order_by(FinancePosting.id)))
        debit=sum(x.amount_paise for x in lines if x.side=="debit")
        credit=sum(x.amount_paise for x in lines if x.side=="credit")
        result.append({"id":journal.id,"order_id":journal.payment_order_id,
                       "source_type":journal.source_type,"source_id":journal.source_id,
                       "description":journal.description,"debit_paise":debit,
                       "credit_paise":credit,"balanced":debit==credit and debit>0,
                       "postings":[{"account":x.account,"side":x.side,"amount_paise":x.amount_paise}
                                   for x in lines]})
    return result


@router.get("/admin/payments/orders/{order_id}/audit")
def order_audit(order_id:str,admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    if not db.get(PaymentOrder,order_id):
        raise HTTPException(404,"Order not found.")
    events=list(db.scalars(select(PaymentAudit).where(PaymentAudit.payment_order_id==order_id)
                           .order_by(PaymentAudit.id.desc()).limit(100)))
    return [{"action":a.action,"details":a.details,"created_at":a.created_at.isoformat()}
            for a in events]


class SupportInput(BaseModel):
    model_config=ConfigDict(extra="forbid")
    description:str=Field(min_length=12,max_length=500)


@router.get("/student/finance/history")
def student_payment_history(student:User=Depends(require_student),db:Session=Depends(get_db)):
    orders=list(db.scalars(select(PaymentOrder).where(
        PaymentOrder.student_id==student.id).order_by(
        PaymentOrder.created_at.desc()).limit(100)))
    result=[]
    for order in orders:
        refunds=list(db.scalars(select(PaymentRefund).where(
            PaymentRefund.payment_order_id==order.id)))
        cases=list(db.scalars(select(PaymentSupportCase).where(
            PaymentSupportCase.payment_order_id==order.id,
            PaymentSupportCase.student_id==student.id)))
        result.append({
            "id":order.id,"course_id":order.course_id,"provider":order.provider,
            "status":order.status,"amount_paise":order.amount_paise,
            "created_at":order.created_at.isoformat() if order.created_at else None,
            "refunds":[{"id":x.id,"amount_paise":x.amount_paise,"status":x.status}
                       for x in refunds],
            "support_cases":[{"id":x.id,"status":x.status} for x in cases],
        })
    return result


@router.post("/student/payments/{order_id}/support",dependencies=[Depends(verify_origin)])
def open_support_case(order_id:str,data:SupportInput,student:User=Depends(require_student),db:Session=Depends(get_db)):
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order_id,
                    PaymentOrder.student_id==student.id))
    if not order:
        raise HTTPException(404,"Payment order not found.")
    case=PaymentSupportCase(id=str(uuid4()),payment_order_id=order.id,student_id=student.id,
                            description=data.description)
    db.add(case)
    alert(db,"support:"+case.id,"Student reported a payment issue: "+order.id[:12])
    audit(db,"support_case_opened",order.id,student.id,{"case_id":case.id})
    db.commit()
    return {"case_id":case.id,"status":case.status}



class DisputeReport(BaseModel):
    model_config=ConfigDict(extra="forbid")
    provider_dispute_id:str=Field(min_length=4,max_length=128,pattern=r"^[A-Za-z0-9_-]+$")
    amount_paise:int=Field(gt=0)
    note:str=Field(default="",max_length=400)


@router.post("/admin/payments/orders/{order_id}/disputes",dependencies=[Depends(verify_origin)])
def record_dispute(order_id:str,data:DisputeReport,admin:User=Depends(require_admin),
                   db:Session=Depends(get_db)):
    """Record a dispute reported in the PSP dashboard, pending independent evidence.
    This does not revoke access or alter recognized payment revenue.
    """
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order_id).with_for_update())
    if not order or order.status!="paid":
        raise HTTPException(409,"Disputes require a verified paid order.")
    if data.amount_paise>order.amount_paise:
        raise HTTPException(409,"Disputed amount exceeds payment amount.")
    existing=db.scalar(select(PaymentDispute).where(
        PaymentDispute.provider==order.provider,
        PaymentDispute.provider_dispute_id==data.provider_dispute_id))
    if existing:
        if existing.payment_order_id!=order.id or existing.amount_paise!=data.amount_paise:
            raise HTTPException(409,"Conflicting dispute reference.")
        return {"id":existing.id,"status":existing.status}
    entry=PaymentDispute(id=str(uuid4()),payment_order_id=order.id,provider=order.provider,
                         provider_dispute_id=data.provider_dispute_id,amount_paise=data.amount_paise,
                         status="reported_unverified",evidence_note=data.note,updated_at=utcnow())
    db.add(entry)
    audit(db,"dispute_reported",order.id,admin.id,{"dispute_id":entry.id})
    alert(db,"dispute:"+entry.id,"Dispute requires provider investigation: "+order.id[:12],"critical")
    db.commit()
    return {"id":entry.id,"status":entry.status}


class SettlementReport(BaseModel):
    model_config=ConfigDict(extra="forbid")
    provider:str=Field(min_length=2,max_length=32)
    external_reference:str=Field(min_length=4,max_length=128)
    entry_type:str=Field(pattern="^(payment|refund|adjustment)$")
    payment_order_id:str|None=Field(default=None,max_length=36)
    gross_paise:int
    fee_paise:int=Field(ge=0)
    tax_paise:int=Field(ge=0)
    net_paise:int
    settlement_reference:str|None=Field(default=None,max_length=128)


@router.post("/admin/payments/settlements",dependencies=[Depends(verify_origin)])
def register_settlement_report(data:SettlementReport,admin:User=Depends(require_admin),
                               db:Session=Depends(get_db)):
    """Operator-entered settlement evidence is explicitly UNVERIFIED.
    Never write financial journal postings from a claimed bank settlement.
    """
    if data.provider not in PROVIDERS:
        raise HTTPException(422,"Unsupported provider.")
    if data.net_paise!=data.gross_paise-data.fee_paise-data.tax_paise:
        raise HTTPException(422,"Settlement amount does not balance.")
    if data.payment_order_id:
        order=db.get(PaymentOrder,data.payment_order_id)
        if not order or order.provider!=data.provider:
            raise HTTPException(409,"Order/provider mismatch.")
        if data.entry_type=="payment" and (order.status!="paid" or data.gross_paise!=order.amount_paise):
            raise HTTPException(409,"Settlement does not match verified payment.")
    existing=db.scalar(select(SettlementEntry).where(
        SettlementEntry.provider==data.provider,
        SettlementEntry.external_reference==data.external_reference,
        SettlementEntry.entry_type==data.entry_type))
    if existing:
        if (existing.gross_paise!=data.gross_paise or
            existing.net_paise!=data.net_paise or existing.fee_paise!=data.fee_paise or
            existing.tax_paise!=data.tax_paise or
            existing.payment_order_id!=data.payment_order_id):
            raise HTTPException(409,"Settlement reference conflicts with different amounts or order.")
        return {"id":existing.id,"status":existing.review_status}
    entry=SettlementEntry(id=str(uuid4()),provider=data.provider,
        external_reference=data.external_reference,entry_type=data.entry_type,
        payment_order_id=data.payment_order_id,gross_paise=data.gross_paise,
        fee_paise=data.fee_paise,tax_paise=data.tax_paise,net_paise=data.net_paise,
        settlement_reference=data.settlement_reference,review_status="unverified")
    db.add(entry)
    audit(db,"settlement_reported",data.payment_order_id,admin.id,{"entry_id":entry.id})
    db.commit()
    return {"id":entry.id,"status":entry.review_status}


@router.get("/admin/payments/outbox")
def read_payment_outbox(admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    rows=list(db.scalars(select(PaymentOutbox).order_by(
        PaymentOutbox.created_at.desc()).limit(100)))
    return [{"id":x.id,"topic":x.topic,"status":x.status,"created_at":x.created_at.isoformat()}
            for x in rows]


@router.get("/admin/payments/support")
def list_payment_support(admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    cases=list(db.scalars(select(PaymentSupportCase).order_by(
        PaymentSupportCase.created_at.desc()).limit(100)))
    return [{"id":x.id,"payment_order_id":x.payment_order_id,
             "status":x.status,"description":x.description} for x in cases]


class SupportResolution(BaseModel):
    model_config=ConfigDict(extra="forbid")
    status:str=Field(pattern="^(open|investigating|resolved)$")


@router.put("/admin/payments/support/{case_id}",dependencies=[Depends(verify_origin)])
def update_payment_support(case_id:str,data:SupportResolution,
                           admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    case=db.scalar(select(PaymentSupportCase).where(
        PaymentSupportCase.id==case_id).with_for_update())
    if not case:
        raise HTTPException(404,"Support case not found.")
    if case.status!=data.status:
        before=case.status
        case.status=data.status
        audit(db,"support_status_change",case.payment_order_id,admin.id,
              {"case_id":case.id,"old":before,"new":case.status})
        db.commit()
    return {"id":case.id,"status":case.status}


@router.post("/admin/payments/alerts/{alert_id}/acknowledge",dependencies=[Depends(verify_origin)])
def acknowledge_payment_alert(alert_id:str,admin:User=Depends(require_admin),
                              db:Session=Depends(get_db)):
    record=db.scalar(select(PaymentAlert).where(PaymentAlert.id==alert_id).with_for_update())
    if not record:
        raise HTTPException(404,"Alert not found.")
    if record.status=="open":
        record.status="acknowledged"
        record.resolved_at=utcnow()
        audit(db,"alert_acknowledged",actor_id=admin.id,details={"alert_id":record.id})
        db.commit()
    return {"id":record.id,"status":record.status}


def run_finance_checks(db:Session):
    """Durable operational exceptions: do not mark uncertain payments failed."""
    cutoff=utcnow()-timedelta(hours=2)
    uncertain=list(db.scalars(select(PaymentOrder).where(
        PaymentOrder.status.in_(("initiated","pending","review")),
        PaymentOrder.created_at<cutoff).limit(30)))
    for o in uncertain:
        alert(db,"stale:"+o.id,"Payment remains unresolved: "+o.id[:12])
    old_events=list(db.scalars(select(PaymentWebhookEvent).where(
        PaymentWebhookEvent.status=="received",
        PaymentWebhookEvent.attempts>=5).limit(30)))
    for event in old_events:
        alert(db,"webhook:"+event.id,"Repeated webhook verification failures: "+event.id[:12])
    db.commit()


def finance_reconciliation_tick():
    """Recheck provider refunds, record exceptions, never execute money movement."""
    with SessionLocal() as db:
        run_finance_checks(db)
    # Refund status reconciliation is read-only and safe when the global
    # checkout flag is disabled. No automatic refund creation or retries.
    with SessionLocal() as db:
        ids=list(db.scalars(select(PaymentRefund.id).where(
            PaymentRefund.status.in_(("requested","pending","review")),
            PaymentRefund.created_at<utcnow()-timedelta(seconds=60)
        ).limit(15)))
    for refund_id in ids:
        try:
            with SessionLocal() as db:
                refund=db.scalar(select(PaymentRefund).where(
                    PaymentRefund.id==refund_id).with_for_update(skip_locked=True))
                if refund is not None:
                    verify_refund(db,refund)
        except Exception:
            log.warning("finance_refund_recheck_failed refund_id=%s",refund_id)
