"""Optional email verification and bot protection, controlled only by admins."""
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import secrets
import time
from urllib.parse import urlsplit
from urllib.request import Request as HttpRequest, urlopen

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool
from sqlalchemy import Boolean, Integer, String, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from .main import (
    Base, COOKIE_SECURE, FRONTEND_ORIGIN, JWT_SECRET, Role, SessionLocal, User,
    get_db, hash_slots, password_hash, require_admin, verify_origin,
)

from .audit_trail import record_activity

router = APIRouter()
log = logging.getLogger("uvicorn.error")


class SecuritySettings(Base):
    __tablename__ = "security_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enable_otp: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    enable_captcha: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class EmailChallenge(Base):
    __tablename__ = "email_challenges"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    sent_at: Mapped[int] = mapped_column(Integer, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)


class RateBucket(Base):
    __tablename__ = "auth_rate_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[int] = mapped_column(Integer, nullable=False, index=True)


def keyed(value: str) -> str:
    return hmac.new(JWT_SECRET.encode(), value.encode(), hashlib.sha256).hexdigest()


def audit(event: str, user_id: int | None = None):
    # No emails, identifiers, IPs, passwords, OTPs or provider credentials in logs.
    log.info("auth_security event=%s user_id=%s", event, user_id if user_id is not None else "-")


def settings() -> tuple[bool, bool]:
    with SessionLocal() as db:
        row = db.get(SecuritySettings, 1)
        if row is None:
            raise HTTPException(503, "Security settings unavailable.")
        return row.enable_otp, row.enable_captcha


def email_ready() -> bool:
    return bool(os.getenv("BREVO_API_KEY") and os.getenv("BREVO_SENDER_EMAIL"))


def captcha_ready() -> bool:
    return bool(os.getenv("TURNSTILE_SITE_KEY") and os.getenv("TURNSTILE_SECRET_KEY"))


def public_settings():
    otp, captcha = settings()
    return {"enable_otp": otp, "enable_captcha": captcha,
            "captcha_site_key": os.getenv("TURNSTILE_SITE_KEY", "") if captcha else ""}


@router.get("/auth/security-settings")
def public_security_settings():
    return public_settings()


@router.get("/admin/security-settings")
def admin_security_settings(admin: User = Depends(require_admin)):
    return {**public_settings(), "otp_configured": email_ready(), "captcha_configured": captcha_ready()}


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enable_otp: StrictBool
    enable_captcha: StrictBool
    password: str = Field(min_length=1, max_length=128)


@router.put("/admin/security-settings", dependencies=[Depends(verify_origin)])
def update_security(data: SettingsUpdate, request: Request,
                    admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    admin_id, stored_hash = admin.id, admin.password_hash
    db.rollback()
    rate_limit("settings", str(admin_id), 10, 300)
    with hash_slots:
        valid = password_hash.verify(data.password, stored_hash)
    if not valid:
        raise HTTPException(403, "Administrator password is incorrect.")
    if data.enable_otp and not email_ready():
        raise HTTPException(409, "Configure Brevo email credentials before enabling OTP.")
    if data.enable_captcha and not captcha_ready():
        raise HTTPException(409, "Configure Cloudflare Turnstile keys before enabling CAPTCHA.")
    row = db.scalar(select(SecuritySettings).where(SecuritySettings.id == 1).with_for_update())
    if row is None:
        raise HTTPException(503, "Security settings unavailable.")
    if row.enable_otp != data.enable_otp:
        # In-flight challenges cannot be reused after switching modes.
        db.execute(delete(EmailChallenge))
    if (row.enable_otp, row.enable_captcha) != (data.enable_otp, data.enable_captcha):
        record_activity(db, admin, "edit", "security_settings", 1,
                        f'Edited security settings: enable_otp {row.enable_otp} → {data.enable_otp}; '
                        f'enable_captcha {row.enable_captcha} → {data.enable_captcha}.')
    row.enable_otp, row.enable_captcha = data.enable_otp, data.enable_captcha
    db.commit()
    audit(f"settings_changed_otp_{data.enable_otp}_captcha_{data.enable_captcha}", admin_id)
    return admin_security_settings(admin)


def insert_for(db: Session, model):
    return (pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert)(model)


def rate_key(scope: str, identity: str, seconds: int, now: int):
    return keyed(f"rate:{scope}:{identity}:{seconds}:{now // seconds}")


def rate_limit(scope: str, identity: str, limit: int, seconds: int):
    """Atomic fixed-window counters shared across workers; independent transaction."""
    now = int(time.time())
    key = rate_key(scope, identity, seconds, now)
    expires = (now // seconds + 1) * seconds
    with SessionLocal() as db:
        if secrets.randbelow(64) == 0:
            db.execute(delete(RateBucket).where(RateBucket.expires_at < now))
            db.execute(delete(EmailChallenge).where(EmailChallenge.expires_at < now - 3600))
        statement = insert_for(db, RateBucket).values(key=key, count=1, expires_at=expires)
        statement = statement.on_conflict_do_update(
            index_elements=[RateBucket.key], set_={"count": RateBucket.count + 1},
            where=RateBucket.count < limit,
        ).returning(RateBucket.count)
        count = db.scalar(statement)
        db.commit()
    if count is None:
        audit(f"rate_limited_{scope}")
        raise HTTPException(429, "Too many attempts. Please try again later.",
                            headers={"Retry-After": str(max(1, expires - now))})


def clear_rate(scope: str, identity: str, seconds: int):
    with SessionLocal() as db:
        db.execute(delete(RateBucket).where(RateBucket.key == rate_key(scope, identity, seconds, int(time.time()))))
        db.commit()


def source_ip(request: Request) -> str:
    # Railway edge supplies X-Real-IP; only the private gateway forwards it.
    # Never use an arbitrary X-Forwarded-For chain. On local deployments use peer.
    value = request.headers.get("x-exam-client-ip") if COOKIE_SECURE else None
    try:
        return str(ipaddress.ip_address(value or (request.client.host if request.client else "0.0.0.0")))
    except ValueError:
        return "unknown"


def post_json(url: str, payload: dict, headers: dict):
    req = HttpRequest(url, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", **headers}, method="POST")
    with urlopen(req, timeout=8) as result:
        return json.load(result)


def verify_captcha(enabled: bool, token: str | None, action: str):
    if not enabled:
        return
    if not captcha_ready():
        raise HTTPException(503, "Human verification is temporarily unavailable.")
    if not token:
        raise HTTPException(400, "Complete human verification and try again.")
    try:
        result = post_json("https://challenges.cloudflare.com/turnstile/v0/siteverify",
                           {"secret": os.environ["TURNSTILE_SECRET_KEY"], "response": token}, {})
    except Exception:
        audit("captcha_unavailable")
        raise HTTPException(503, "Human verification is temporarily unavailable.") from None
    if (result.get("success") is not True or result.get("action") != action
            or result.get("hostname") != urlsplit(FRONTEND_ORIGIN).hostname):
        audit("captcha_rejected")
        raise HTTPException(400, "Human verification failed. Please try again.")
    # Additional atomic replay protection even if provider validations race.
    now = int(time.time())
    with SessionLocal() as db:
        key = keyed(f"captcha:{token}")
        stmt = insert_for(db, RateBucket).values(key=key, count=1, expires_at=now + 600)
        accepted = db.scalar(stmt.on_conflict_do_nothing(index_elements=[RateBucket.key]).returning(RateBucket.key))
        db.commit()
    if accepted is None:
        raise HTTPException(400, "Human verification was already used. Please try again.")


def send_email(email: str, code: str, purpose: str):
    if not email_ready():
        raise HTTPException(503, "Email verification is temporarily unavailable.")
    subject = "examApp email verification" if purpose == "signup" else "examApp password reset"
    try:
        post_json("https://api.brevo.com/v3/smtp/email", {
            "sender": {"name": "examApp", "email": os.environ["BREVO_SENDER_EMAIL"]},
            "to": [{"email": email}], "subject": subject,
            "textContent": f"Your examApp code is {code}. It expires in 5 minutes. Do not share this code. If you did not request it, ignore this email.",
        }, {"api-key": os.environ["BREVO_API_KEY"]})
    except Exception:
        audit("email_delivery_failed")
        raise HTTPException(503, "Email delivery failed. Please try again later.") from None


def challenge_key(purpose: str, email: str) -> str:
    return keyed(f"challenge:{purpose}:{email}")


def digest_for(key: str, code: str) -> str:
    return keyed(f"otp:{key}:{code}")


def issue_code(email: str, purpose: str):
    now = int(time.time())
    key = challenge_key(purpose, email)
    code = f"{secrets.randbelow(1000000):06d}"
    digest = digest_for(key, code)
    with SessionLocal() as db:
        # Remove expired rows opportunistically; allow cooldown to remain intact.
        db.execute(delete(EmailChallenge).where(EmailChallenge.expires_at < now - 3600))
        db.execute(delete(RateBucket).where(RateBucket.expires_at < now))
        stmt = insert_for(db, EmailChallenge).values(
            key=key, digest=digest, sent_at=now, expires_at=now + 300, attempts=5)
        stmt = stmt.on_conflict_do_update(
            index_elements=[EmailChallenge.key],
            set_={"digest": digest, "sent_at": now, "expires_at": now + 300, "attempts": 5},
            where=EmailChallenge.sent_at <= now - 60,
        ).returning(EmailChallenge.key)
        accepted = db.scalar(stmt)
        db.commit()
    if accepted is None:
        raise HTTPException(429, "Please wait 60 seconds before requesting another code.")
    try:
        send_email(email, code, purpose)
    except HTTPException:
        with SessionLocal() as db:
            row = db.scalar(select(EmailChallenge).where(EmailChallenge.key == key).with_for_update())
            if row and row.digest == digest:
                row.expires_at = 0
                db.commit()
        raise
    audit(f"otp_sent_{purpose}")


def consume_code(db: Session, email: str, code: str | None, purpose: str):
    key = challenge_key(purpose, email)
    row = db.scalar(select(EmailChallenge).where(EmailChallenge.key == key).with_for_update())
    if not row or row.expires_at <= int(time.time()) or row.attempts <= 0 or not code:
        db.rollback()
        raise HTTPException(400, "Invalid or expired verification code. Request a new code.")
    if not hmac.compare_digest(row.digest, digest_for(key, code)):
        row.attempts -= 1
        db.commit()
        audit(f"otp_invalid_{purpose}")
        raise HTTPException(400, "Invalid or expired verification code. Request a new code if needed.")
    # Account creation/password change and code consumption commit atomically.
    db.delete(row)


class SendCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    captcha_token: str | None = Field(default=None, max_length=2048)


def request_code(data: SendCode, request: Request, purpose: str):
    otp, captcha = settings()
    if not otp:
        raise HTTPException(409, "Email verification is disabled.")
    if not email_ready():
        raise HTTPException(503, "Email verification is temporarily unavailable.")
    email = data.email.lower()
    rate_limit("otp_ip", source_ip(request), 30, 3600)
    verify_captcha(captcha, data.captcha_token, f"{purpose}_send")
    rate_limit("otp_email", email, 5, 3600)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        eligible = (user is None if purpose == "signup" else
                    user is not None and user.role == Role.STUDENT.value and user.email_verified_at is not None)
    if eligible:
        rate_limit("otp_global", "all", 250, 86400)
        issue_code(email, purpose)
    return {"message": "If the address is eligible, a verification code has been sent."}


@router.post("/auth/signup-code", status_code=202, dependencies=[Depends(verify_origin)])
def signup_code(data: SendCode, request: Request):
    return request_code(data, request, "signup")


@router.post("/auth/reset-code", status_code=202, dependencies=[Depends(verify_origin)])
def reset_code(data: SendCode, request: Request):
    return request_code(data, request, "reset")


class ResetPassword(SendCode):
    otp: str = Field(pattern=r"^[0-9]{6}$")
    password: str = Field(min_length=12, max_length=128)


@router.post("/auth/reset-password", dependencies=[Depends(verify_origin)])
def reset_password(data: ResetPassword, request: Request, db: Session = Depends(get_db)):
    otp, captcha = settings()
    if not otp:
        raise HTTPException(409, "Password recovery is disabled. Contact your administrator.")
    if not data.password.strip():
        raise HTTPException(422, "Enter a nonblank password.")
    email = data.email.lower()
    rate_limit("reset_ip", source_ip(request), 100, 300)
    verify_captcha(captcha, data.captcha_token, "reset")
    rate_limit("reset_email", email, 10, 300)
    with hash_slots:
        hashed = password_hash.hash(data.password)
    consume_code(db, email, data.otp, "reset")
    user = db.scalar(select(User).where(User.email == email).with_for_update())
    if not user or user.role != Role.STUDENT.value or user.email_verified_at is None:
        db.rollback()
        raise HTTPException(400, "Invalid or expired verification code.")
    user.password_hash = hashed
    user.session_version += 1
    user_id = user.id
    record_activity(db, user, "edit", "user", user.id, f'Password recovered for account "{user.email}".')
    db.commit()
    audit("password_reset", user_id)
    return {"message": "Password changed. Sign in using your new password."}
