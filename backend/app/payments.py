"""Provider-agnostic checkout for paid exam sets. Never trust browser payment status."""
import base64
import hashlib
import hmac
import json
import os
import asyncio
import logging
import random
import re
from datetime import timedelta, timezone
from datetime import datetime
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request as HttpRequest, urlopen
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, func, select, Index
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .main import Base, User, SessionLocal, get_db, require_admin, verify_origin
from .exams import require_student
from .catalogue import Course, CoursePresentation, Enrollment

log = logging.getLogger(__name__)

def utcnow():
    return datetime.now(timezone.utc)

def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)



class PaymentSettings(Base):
    __tablename__ = "payment_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    is_payment_enabled: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    provider: Mapped[str] = mapped_column(String(32), server_default="razorpay", nullable=False)


class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    __table_args__ = (
        UniqueConstraint("provider", "provider_order_id"),
        UniqueConstraint("provider", "provider_payment_id"),
        CheckConstraint("amount_paise > 0"),
        CheckConstraint("status IN ('initiated', 'pending', 'paid', 'failed', 'expired', 'review')", name="payment_orders_state_check"),
        UniqueConstraint("student_id", "request_key", name="uq_payment_orders_student_request_key"),
        Index("ix_payment_orders_due", "next_check_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    status: Mapped[str] = mapped_column(String(16), server_default="initiated")
    request_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_key"),
                      CheckConstraint("status IN ('received', 'processed', 'ignored')"),
                      Index("ix_payment_webhooks_due", "next_attempt_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    event_key: Mapped[str] = mapped_column(String(128))
    provider_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="received")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PaymentTransition(Base):
    __tablename__ = "payment_transitions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("payment_orders.id"), index=True)
    previous_status: Mapped[str] = mapped_column(String(16))
    new_status: Mapped[str] = mapped_column(String(16))
    cause: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


ALLOWED = {
    "initiated": {"pending", "review", "failed"},
    "pending": {"paid", "failed", "expired", "review"},
    "review": {"pending", "paid", "failed", "expired"},
    "paid": set(), "failed": set(), "expired": set(),
}


def transition(db: Session, order: PaymentOrder, state: str, cause: str):
    if state == order.status:
        return
    if state not in ALLOWED.get(order.status, set()):
        raise RuntimeError(f"Invalid payment state transition: {order.status} -> {state}")
    db.add(PaymentTransition(order_id=order.id, previous_status=order.status,
                             new_status=state, cause=cause))
    order.status = state
    order.updated_at = utcnow()


def reschedule(order: PaymentOrder):
    # Bounded exponential backoff with jitter. No automatic re-issue of a charge.
    order.attempt_count = min(order.attempt_count + 1, 1000)
    delay = min(1800, 15 * (2 ** min(order.attempt_count, 7)))
    order.next_check_at = utcnow() + timedelta(seconds=random.uniform(delay * .75, delay * 1.25))
    order.updated_at = utcnow()



def config(db: Session):
    row = db.get(PaymentSettings, 1)
    if row is None:
        raise HTTPException(503, "Payment configuration unavailable.")
    return row


def require_env(*names):
    values = [os.getenv(n, "").strip() for n in names]
    if not all(values):
        raise HTTPException(503, "Selected payment provider is not configured.")
    return values


def request_json(url: str, method="GET", body=None, headers=None):
    """Only call fixed provider API hosts; secrets remain on the backend."""
    data = json.dumps(body).encode() if body is not None else None
    req = HttpRequest(url, data=data, method=method,
                      headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(req, timeout=12) as response:
            return json.load(response)
    except (HTTPError, URLError, TimeoutError, ValueError):
        raise HTTPException(502, "Payment provider is unavailable. Please retry or contact support.") from None


class Provider:
    code: str

    def ready(self): raise NotImplementedError
    def create_order(self, order: PaymentOrder, student: User): raise NotImplementedError
    def verify(self, order: PaymentOrder, payload: dict | None): raise NotImplementedError
    def webhook(self, raw: bytes, headers): raise NotImplementedError
    def recover_order(self, order: PaymentOrder): raise NotImplementedError
    def resume(self, order: PaymentOrder): raise NotImplementedError
    def terminal_state(self, order: PaymentOrder): return None


class Razorpay(Provider):
    code = "razorpay"

    def ready(self):
        return bool(os.getenv("RAZORPAY_KEY_ID") and os.getenv("RAZORPAY_KEY_SECRET")
                    and os.getenv("RAZORPAY_WEBHOOK_SECRET"))

    def auth(self):
        key, secret = require_env("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET")
        return {"Authorization": "Basic " + base64.b64encode(f"{key}:{secret}".encode()).decode()}

    def create_order(self, order, student):
        key, = require_env("RAZORPAY_KEY_ID")
        result = request_json("https://api.razorpay.com/v1/orders", "POST",
                              {"amount": order.amount_paise, "currency": "INR",
                               "receipt": order.id},
                              self.auth())
        if (not isinstance(result.get("id"), str) or
            result.get("amount") != order.amount_paise or result.get("currency") != "INR"):
            raise HTTPException(502, "Invalid payment provider order response.")
        return result["id"], {"checkout": "razorpay", "key_id": key, "order_id": result["id"]}

    def recover_order(self, order):
        # The provider receipt is the merchant order UUID. Do not reissue the
        # create request after an ambiguous network failure.
        result = request_json("https://api.razorpay.com/v1/orders?" +
                              urlencode({"receipt":order.id, "count":10}), headers=self.auth())
        items = [x for x in result.get("items", []) if x.get("receipt")==order.id
                 and x.get("amount")==order.amount_paise and x.get("currency")=="INR"]
        if len(items) != 1:
            return None
        return items[0]["id"]

    def resume(self, order):
        key, = require_env("RAZORPAY_KEY_ID")
        return {"checkout":"razorpay", "key_id":key, "order_id":order.provider_order_id}

    def terminal_state(self, order):
        # Razorpay orders can remain payable; no age-only failure inference.
        return None

    def verify(self, order, payload):
        if payload:
            payment_id = payload.get("payment_id", "")
            signature = payload.get("signature", "")
            if not isinstance(payment_id, str) or not isinstance(signature, str) or len(payment_id)>128:
                raise HTTPException(400, "Invalid payment confirmation.")
            secret, = require_env("RAZORPAY_KEY_SECRET")
            digest = hmac.new(secret.encode(), (order.provider_order_id+"|"+payment_id).encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(digest, signature):
                raise HTTPException(400, "Payment signature verification failed.")
            result = request_json("https://api.razorpay.com/v1/payments/"+quote(payment_id, safe=""),headers=self.auth())
            return (result.get("id")==payment_id and result.get("order_id")==order.provider_order_id and
                    result.get("status")=="captured" and result.get("captured") is True and
                    result.get("currency")=="INR" and result.get("amount")==order.amount_paise,
                    payment_id)
        # Webhook/polling fallback: confirm the *captured* payment on the provider.
        result=request_json("https://api.razorpay.com/v1/orders/"+quote(order.provider_order_id,safe="")+"/payments", headers=self.auth())
        for item in result.get("items", []):
            if (item.get("order_id")==order.provider_order_id and item.get("status")=="captured"
                    and item.get("captured") is True and item.get("amount")==order.amount_paise
                    and item.get("currency")=="INR"):
                return True, item.get("id")
        return False, None

    def webhook(self, raw, headers):
        secret, = require_env("RAZORPAY_WEBHOOK_SECRET")
        given = headers.get("x-razorpay-signature", "")
        digest = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest, given):
            raise HTTPException(400, "Invalid webhook signature.")
        event=json.loads(raw)
        pay=event.get("payload",{}).get("payment",{}).get("entity",{})
        paid_order=event.get("payload",{}).get("order",{}).get("entity",{})
        return ((pay.get("order_id") or paid_order.get("id")) if event.get("event") in ("payment.captured","order.paid") else None)


class Cashfree(Provider):
    code = "cashfree"

    def base(self):
        return "https://sandbox.cashfree.com/pg" if os.getenv("CASHFREE_ENV", "sandbox")=="sandbox" else "https://api.cashfree.com/pg"

    def headers(self):
        client, secret=require_env("CASHFREE_CLIENT_ID", "CASHFREE_CLIENT_SECRET")
        return {"x-client-id":client,"x-client-secret":secret,"x-api-version":"2025-01-01"}

    def ready(self):
        return bool(os.getenv("CASHFREE_CLIENT_ID") and os.getenv("CASHFREE_CLIENT_SECRET"))

    def create_order(self, order, student):
        if not student.phone:
            raise HTTPException(409, "Add a verified contact number to your profile before using Cashfree.")
        result=request_json(self.base()+"/orders", "POST", {
            "order_id":order.id, "order_amount":float(Decimal(order.amount_paise)/100),
            "order_currency":"INR", "customer_details":{"customer_id":str(student.id),
            "customer_email":student.email, "customer_phone":student.phone}
        },{**self.headers(), "x-idempotency-key":order.id, "x-request-id":order.id})
        if result.get("order_id")!=order.id or not isinstance(result.get("payment_session_id"),str):
            raise HTTPException(502, "Invalid payment provider order response.")
        return order.id, {"checkout":"cashfree","payment_session_id":result["payment_session_id"],
                          "mode":"sandbox" if os.getenv("CASHFREE_ENV","sandbox")=="sandbox" else "production"}

    def recover_order(self, order):
        # Cashfree order_id was reserved before the outbound request.
        result=request_json(self.base()+"/orders/"+quote(order.id,safe=""), headers=self.headers())
        if (result.get("order_id")==order.id and result.get("order_currency")=="INR" and
            Decimal(str(result.get("order_amount","-1")))*100==order.amount_paise):
            return order.id
        return None

    def resume(self, order):
        result=request_json(self.base()+"/orders/"+quote(order.provider_order_id,safe=""), headers=self.headers())
        if (result.get("order_id")!=order.provider_order_id or result.get("order_currency")!="INR" or
            Decimal(str(result.get("order_amount","-1")))*100!=order.amount_paise):
            raise HTTPException(409,"Order verification failed. Contact support.")
        token=result.get("payment_session_id")
        if not token:
            raise HTTPException(409,"Checkout session unavailable. Check payment status.")
        return {"checkout":"cashfree","payment_session_id":token,
                "mode":"sandbox" if os.getenv("CASHFREE_ENV","sandbox")=="sandbox" else "production"}

    def terminal_state(self, order):
        result=request_json(self.base()+"/orders/"+quote(order.provider_order_id,safe=""),headers=self.headers())
        if (result.get("order_id")==order.provider_order_id and result.get("order_currency")=="INR" and
            Decimal(str(result.get("order_amount","-1")))*100==order.amount_paise and
            result.get("order_status") in ("EXPIRED","TERMINATED")):
            return "expired"
        return None

    def verify(self, order, payload):
        result=request_json(self.base()+"/orders/"+quote(order.provider_order_id,safe=""), headers=self.headers())
        paid=(result.get("order_id")==order.provider_order_id and result.get("order_status")=="PAID"
              and result.get("order_currency")=="INR" and
              Decimal(str(result.get("order_amount","-1")))*100==order.amount_paise)
        return paid, order.provider_order_id if paid else None

    def webhook(self, raw, headers):
        secret,=require_env("CASHFREE_CLIENT_SECRET")
        timestamp=headers.get("x-webhook-timestamp","")
        given=headers.get("x-webhook-signature","")
        # Provider retries may arrive much later than their signed event timestamp.
        # HMAC authentication plus idempotent paid status protects against replay.
        if not timestamp.isdigit() or not (10 <= len(timestamp) <= 13):
            raise HTTPException(400, "Invalid webhook timestamp.")
        digest=base64.b64encode(hmac.new(secret.encode(), timestamp.encode()+raw, hashlib.sha256).digest()).decode()
        if not hmac.compare_digest(digest,given):
            raise HTTPException(400, "Invalid webhook signature.")
        event=json.loads(raw)
        if event.get("type")!="PAYMENT_SUCCESS_WEBHOOK":
            return None
        return event.get("data",{}).get("order",{}).get("order_id")


PROVIDERS = {p.code:p for p in (Razorpay(),Cashfree())}
router = APIRouter(tags=["Payments"])


class SettingsUpdate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    is_payment_enabled: bool
    provider: str = Field(min_length=1,max_length=32)


@router.get("/payments/settings")
def public_settings(db:Session=Depends(get_db)):
    settings=config(db)
    provider=PROVIDERS.get(settings.provider)
    ready=bool(provider and provider.ready())
    return {"is_payment_enabled":settings.is_payment_enabled and ready,
            "provider":settings.provider if ready else None}


@router.get("/admin/payments/settings")
def admin_settings(admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    settings=config(db)
    return {"is_payment_enabled":settings.is_payment_enabled,"provider":settings.provider,
            "providers":[{"code":k,"name":k.title(),"configured":v.ready()} for k,v in PROVIDERS.items()]}


@router.get("/admin/payments/orders")
def admin_payment_orders(admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    rows=db.execute(select(PaymentOrder,User.email).join(User,PaymentOrder.student_id==User.id)
        .order_by(PaymentOrder.created_at.desc()).limit(50)).all()
    return [{"id":o.id,"course_id":o.course_id,"student_email":email,
             "provider":o.provider,"status":o.status,"amount_paise":o.amount_paise,
             "attempt_count":o.attempt_count,
             "created_at":o.created_at.isoformat() if o.created_at else None}
            for o,email in rows]


@router.post("/admin/payments/orders/{order_id}/reconcile",dependencies=[Depends(verify_origin)])
def admin_reconcile_payment(order_id:str,admin:User=Depends(require_admin),
                            db:Session=Depends(get_db)):
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order_id).with_for_update())
    if not order:
        raise HTTPException(404,"Payment order not found.")
    original_status=order.status
    if order.status in ("initiated","pending","review"):
        reconcile_one(db,order)
        db.refresh(order)
    from .payment_finance import audit
    audit(db,"admin_reconciliation_requested",order.id,admin.id,{
        "before":original_status,"after":order.status})
    db.commit()
    return {"id":order.id,"status":order.status}


@router.put("/admin/payments/settings",dependencies=[Depends(verify_origin)])
def update_settings(data:SettingsUpdate, admin:User=Depends(require_admin),db:Session=Depends(get_db)):
    if data.provider not in PROVIDERS:raise HTTPException(422,"Unsupported payment provider.")
    if data.is_payment_enabled and not PROVIDERS[data.provider].ready():
        raise HTTPException(409,"Configure provider credentials before enabling payments.")
    settings=config(db)
    previous_enabled=settings.is_payment_enabled
    previous_provider=settings.provider
    settings.provider=data.provider
    settings.is_payment_enabled=data.is_payment_enabled
    if previous_enabled!=data.is_payment_enabled or previous_provider!=data.provider:
        from .payment_finance import audit
        audit(db,"payment_settings_changed",actor_id=admin.id,details={
            "previous_enabled":previous_enabled,
            "is_payment_enabled":data.is_payment_enabled,
            "previous_provider":previous_provider,
            "provider":data.provider
        })
    db.commit()
    return admin_settings(admin,db)


def payment_enabled(db):
    settings=config(db)
    provider=PROVIDERS.get(settings.provider)
    if not settings.is_payment_enabled or not provider or not provider.ready():
        raise HTTPException(403,"Payments are currently unavailable.")
    return provider


def checkout_response(order: PaymentOrder):
    # A review state is deliberately not payable until reconciliation resolves it.
    if not order.provider_order_id or order.status != "pending":
        raise HTTPException(409, "Previous payment is being recovered. Check its status.")
    provider = PROVIDERS[order.provider]
    return {"payment_id":order.id, "provider":order.provider,
            "amount_paise":order.amount_paise, "currency":order.currency,
            "checkout":provider.resume(order)}


@router.post("/student/payments/courses/{course_id}/checkout",dependencies=[Depends(verify_origin)])
def checkout(course_id:int,request:Request,student:User=Depends(require_student),db:Session=Depends(get_db)):
    provider=payment_enabled(db)
    raw_key=request.headers.get("idempotency-key")
    if raw_key and not re.fullmatch(r"[A-Za-z0-9_-]{16,80}",raw_key):
        raise HTTPException(422, "Invalid idempotency key.")
    key=raw_key or str(uuid4())
    # The student row lock serializes purchase decisions across app processes.
    db.execute(select(User.id).where(User.id==student.id).with_for_update()).scalar_one()
    prior=db.scalar(select(PaymentOrder).where(
        PaymentOrder.student_id==student.id,PaymentOrder.request_key==key).with_for_update())
    if prior:
        if prior.course_id!=course_id:
            raise HTTPException(409,"Idempotency key belongs to a different exam set.")
        if prior.status=="paid":
            raise HTTPException(409,"This purchase has already been completed.")
        return checkout_response(prior)
    course=db.scalar(select(Course).where(Course.id==course_id,Course.published.is_(True)).with_for_update(read=True))
    if not course or course.access_type!="paid":
        raise HTTPException(404,"Paid exam set not found.")
    if db.get(Enrollment,(course_id,student.id)):
        raise HTTPException(409,"Already enrolled in this exam set.")
    pending=db.scalar(select(PaymentOrder).where(
        PaymentOrder.course_id==course_id,PaymentOrder.student_id==student.id,
        PaymentOrder.status.in_(("initiated","pending","review"))).limit(1))
    if pending:
        raise HTTPException(409,"An earlier payment needs verification. Check its status before retrying.")
    promo=db.get(CoursePresentation,course_id)
    amount=(promo.sale_price_paise or promo.price_paise) if promo else None
    if not amount or amount<100:
        raise HTTPException(409,"Exam set does not have a valid checkout price (minimum ₹1).")
    order=PaymentOrder(id=str(uuid4()),student_id=student.id,course_id=course_id,provider=provider.code,
                       provider_order_id=None,request_key=key,
                       amount_paise=amount,currency="INR",status="initiated",
                       next_check_at=utcnow()+timedelta(seconds=20))
    # Cashfree has a merchant-defined provider order ID that can be
    # looked up after a lost HTTP response. Razorpay is recovered by receipt.
    if provider.code=="cashfree":
        order.provider_order_id=order.id
    db.add(order)
    db.commit()
    try:
        provider_id,checkout_data=provider.create_order(order,student)
    except Exception:
        # An HTTP timeout is ambiguous, not a failed payment. Never
        # blindly re-POST the order with a different provider identifier.
        log.warning("payment_order_create_uncertain order_id=%s provider=%s",order.id,order.provider)
        raise HTTPException(502,"Payment order status is uncertain. Check its status before retrying.") from None
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order.id).with_for_update())
    if order.status not in ("initiated","review"):
        raise HTTPException(409,"Payment state changed. Check the order.")
    order.provider_order_id=provider_id
    transition(db,order,"pending","provider_created")
    order.next_check_at=utcnow()+timedelta(seconds=30)
    db.commit()
    return {"payment_id":order.id,"provider":provider.code,"amount_paise":order.amount_paise,
            "currency":"INR","checkout":checkout_data}


def grant_if_paid(db,order,provider,payload=None):
    if order.status=="paid":return True
    if order.status not in ("pending","review") or not order.provider_order_id:
        return False
    success,payment_id=provider.verify(order,payload)
    if not success:return False
    if not payment_id or len(str(payment_id))>128:
        raise HTTPException(502,"Payment provider returned an invalid reference.")
    # The provider is the source of truth. In one DB transaction create
    # the entitlement, transition and durable transition audit.
    if not db.get(Enrollment,(order.course_id,order.student_id)):
        db.add(Enrollment(course_id=order.course_id,student_id=order.student_id))
    order.provider_payment_id=str(payment_id)
    transition(db,order,"paid","provider_verified")
    order.next_check_at=None
    # Posting, audit and outbox are part of the same transaction as access.
    from .payment_finance import record_capture
    record_capture(db,order)
    db.commit()
    return True


class Confirm(BaseModel):
    model_config=ConfigDict(extra="forbid")
    payment_id: str | None = Field(default=None,max_length=128)
    signature: str | None = Field(default=None,max_length=256)


@router.post("/student/payments/{order_id}/confirm",dependencies=[Depends(verify_origin)])
def confirm(order_id:str,data:Confirm,student:User=Depends(require_student),db:Session=Depends(get_db)):
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order_id,PaymentOrder.student_id==student.id).with_for_update())
    if not order:raise HTTPException(404,"Payment not found.")
    if order.status in ("failed","expired","paid"):
        return {"status":order.status,"course_id":order.course_id}
    if order.status=="initiated" or (order.status=="review" and not order.provider_order_id):
        # Safe, read-only provider recovery. No second external create call.
        if order.next_check_at is None or aware(order.next_check_at)<=utcnow():
            reconcile_one(db,order)
            db.refresh(order)
        return {"status":order.status,"course_id":order.course_id}
    success=grant_if_paid(db,order,PROVIDERS[order.provider],data.model_dump(exclude_none=True) if data.payment_id else None)
    return {"status":"paid" if success else order.status,"course_id":order.course_id}


@router.get("/student/payments/courses/{course_id}/latest")
def latest_payment(course_id:int,student:User=Depends(require_student),db:Session=Depends(get_db)):
    order=db.scalar(select(PaymentOrder).where(
        PaymentOrder.course_id==course_id,PaymentOrder.student_id==student.id,
        PaymentOrder.status.in_(("initiated","pending"))).order_by(PaymentOrder.created_at.desc()).limit(1))
    return {"payment_id":order.id,"status":order.status} if order else {"payment_id":None,"status":None}


@router.get("/student/payments/{order_id}")
def status(order_id:str,student:User=Depends(require_student),db:Session=Depends(get_db)):
    order=db.scalar(select(PaymentOrder).where(PaymentOrder.id==order_id,PaymentOrder.student_id==student.id))
    if not order:raise HTTPException(404,"Payment not found.")
    return {"status":order.status,"course_id":order.course_id}


@router.post("/payments/webhooks/{provider_code}")
async def webhook(provider_code:str,request:Request,db:Session=Depends(get_db)):
    provider=PROVIDERS.get(provider_code)
    if not provider:raise HTTPException(404,"Provider not found.")
    raw=await request.body()
    if len(raw)>256_000:raise HTTPException(413,"Webhook payload too large.")
    try:provider_order_id=provider.webhook(raw,request.headers)
    except (ValueError,TypeError):raise HTTPException(400,"Malformed webhook.") from None
    if provider_code=="razorpay":
        event_id=request.headers.get("x-razorpay-event-id","")
        if not event_id or len(event_id)>128:
            raise HTTPException(400,"Missing valid provider event ID.")
        event_key=event_id
    else:
        # Cashfree webhook delivery lacks a universally unique event ID.
        # An authenticated exact-payload digest is a deterministic inbox key.
        event_key=hashlib.sha256(raw).hexdigest()
    if not provider_order_id:
        # Valid but irrelevant event types do not need further processing.
        return {"ok":True}
    if not isinstance(provider_order_id,str) or len(provider_order_id)>128:
        raise HTTPException(400,"Malformed provider order reference.")
    event=PaymentWebhookEvent(id=str(uuid4()),provider=provider_code,
                              event_key=event_key,provider_order_id=provider_order_id,
                              status="received",next_attempt_at=utcnow())
    try:
        # Returning 2xx is safe only after a durable database commit.
        with db.begin_nested():
            db.add(event)
            db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()  # Exact duplicate event was already persisted.
    return {"ok":True}


def due_retry(attempts: int):
    base=min(1800, 15 * 2 ** min(attempts,7))
    return utcnow()+timedelta(seconds=random.uniform(base*.75,base*1.25))


def reconcile_one(db:Session,order:PaymentOrder):
    if order.status in ("paid","failed","expired"):
        return
    provider=PROVIDERS.get(order.provider)
    if provider is None:
        # Unknown adapter: do not release or fulfill funds.
        transition(db,order,"review","provider_missing")
        reschedule(order)
        db.commit()
        return
    try:
        if order.status=="initiated":
            recovered=provider.recover_order(order)
            if recovered:
                order.provider_order_id=recovered
                transition(db,order,"pending","provider_recovered")
            else:
                # Ambiguous creation must remain blocked until proven safe.
                if aware(order.created_at)<utcnow()-timedelta(hours=1):
                    transition(db,order,"review","provider_unresolved")
                reschedule(order)
                db.commit()
                return
        if order.status=="review" and not order.provider_order_id:
            recovered=provider.recover_order(order)
            if recovered:
                order.provider_order_id=recovered
                transition(db,order,"pending","provider_recovered")
            else:
                reschedule(order)
                db.commit()
                return
        if grant_if_paid(db,order,provider):
            return
        terminal=provider.terminal_state(order)
        if terminal:
            transition(db,order,terminal,"provider_terminal")
            order.next_check_at=None
        else:
            if order.status=="pending" and aware(order.created_at)<utcnow()-timedelta(hours=24):
                transition(db,order,"review","stale_pending")
            reschedule(order)
        db.commit()
    except Exception:
        db.rollback()
        log.warning("payment_reconcile_retry order_id=%s provider=%s",order.id,order.provider)
        with SessionLocal() as retry_db:
            retry=retry_db.scalar(select(PaymentOrder).where(PaymentOrder.id==order.id).with_for_update())
            if retry and retry.status in ("initiated","pending","review"):
                reschedule(retry)
                retry_db.commit()


def reconcile_due(max_items=25):
    # A background reconciliation tick is transactionally safe across several
    # Railway containers. The database row lock is the distributed claim.
    for _ in range(max_items):
        with SessionLocal() as db:
            stmt=(select(PaymentWebhookEvent)
                  .where(PaymentWebhookEvent.status=="received",
                         PaymentWebhookEvent.next_attempt_at<=utcnow())
                  .order_by(PaymentWebhookEvent.next_attempt_at,PaymentWebhookEvent.created_at)
                  .limit(1).with_for_update(skip_locked=True))
            event=db.scalar(stmt)
            if event is None:
                break
            order=db.scalar(select(PaymentOrder).where(
                PaymentOrder.provider==event.provider,
                PaymentOrder.provider_order_id==event.provider_order_id).with_for_update())
            if order is None:
                event.attempts+=1
                event.next_attempt_at=due_retry(event.attempts)
                db.commit()
                continue
            if order.status not in ("paid","failed","expired"):
                # A valid webhook is only a hint. Re-fetch from the provider.
                reconcile_one(db,order)
            if order.status=="paid":
                event.status="processed"
            elif order.status in ("failed","expired"):
                event.status="ignored"
            else:
                event.attempts+=1
                event.next_attempt_at=due_retry(event.attempts)
            db.commit()
    for _ in range(max_items):
        with SessionLocal() as db:
            stmt=(select(PaymentOrder)
                  .where(PaymentOrder.status.in_(("initiated","pending","review")),
                         (PaymentOrder.next_check_at.is_(None) | (PaymentOrder.next_check_at<=utcnow())))
                  .order_by(PaymentOrder.created_at).limit(1)
                  .with_for_update(skip_locked=True))
            order=db.scalar(stmt)
            if order is None:
                break
            reconcile_one(db,order)


async def payment_reconciliation_worker():
    from .database import bounded_int
    interval=bounded_int("PAYMENT_RECONCILIATION_SECONDS",30,10,600)
    while True:
        try:
            await asyncio.to_thread(reconcile_due)
            from .payment_finance import finance_reconciliation_tick
            await asyncio.to_thread(finance_reconciliation_tick)
        except Exception:
            log.exception("payment_reconciliation_tick_failed")
        await asyncio.sleep(interval)
