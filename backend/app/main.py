import os
import asyncio
import time
from uuid import uuid4
from contextlib import suppress
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from enum import Enum
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pydantic import AliasChoices, BaseModel, EmailStr, Field, ConfigDict
from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, String, func, select, text, case, or_, delete, update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError, TimeoutError as PoolTimeout
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .database import application_engine, bounded_int
from .registration import COUNTRIES, Registration, country_options, state_options
JWT_SECRET = os.environ["JWT_SECRET"]
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters long.")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE_NAME = "login_session"
IDLE_TIMEOUT_SECONDS = 300
SESSION_MAX_SECONDS = 12 * 60 * 60
if COOKIE_SECURE:
    origin = urlsplit(FRONTEND_ORIGIN)
    if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
            or origin.path or origin.query or origin.fragment):
        raise RuntimeError("COOKIE_SECURE=true requires FRONTEND_ORIGIN to be the exact HTTPS origin (no trailing slash).")
    if os.getenv("SEED_DEMO_USERS", "false").lower() == "true":
        raise RuntimeError("Public demo credentials are disabled with COOKIE_SECURE=true. Configure a unique admin instead.")

engine = application_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False)
password_hash = PasswordHash.recommended()
dummy_hash = password_hash.hash("not-a-real-user-password")
# Keep memory-intensive Argon2 work bounded on small cloud containers.
hash_slots = BoundedSemaphore(bounded_int("AUTH_HASH_CONCURRENCY", 2, 1, 8))


class Role(str, Enum):
    ADMIN = "admin"
    TEACHER = "teacher"
    STUDENT = "student"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'teacher', 'student')", name="users_valid_role"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(16))
    country: Mapped[str | None] = mapped_column(String(2))
    state: Mapped[str | None] = mapped_column(String(8))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, server_default="student")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    last_activity_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class Credentials(BaseModel):
    email: EmailStr
    username: str | None = Field(default=None, min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    password: str = Field(min_length=8, max_length=128)
    role: Role


class LoginRequest(BaseModel):
    # Backward compatible with API callers that previously sent email.
    identifier: str = Field(min_length=1, max_length=320, validation_alias=AliasChoices("identifier", "username", "email"))
    password: str = Field(min_length=1, max_length=128)
    role: Role | None = None  # Optional legacy client hint; never grants privileges.
    captcha_token: str | None = Field(default=None, max_length=2048)


class UserOut(BaseModel):
    id: int
    email: EmailStr
    username: str | None = None
    role: Role


def user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, username=user.username, role=user.role)


def provision_secondary_admin():
    """Create one extra administrator from explicitly configured private variables.

    Never modify an existing user or password. Remove these variables once the
    extra account has been created, so future starts cannot provision more users.
    """
    email = os.getenv("SECONDARY_ADMIN_EMAIL", "").strip()
    password = os.getenv("SECONDARY_ADMIN_PASSWORD", "")
    username = os.getenv("SECONDARY_ADMIN_USERNAME", "").strip() or None
    if not email and not password and not username:
        return
    if not email or not password:
        raise RuntimeError("Set both SECONDARY_ADMIN_EMAIL and SECONDARY_ADMIN_PASSWORD, or neither.")
    if len(password) < 12 or password.isspace():
        raise RuntimeError("SECONDARY_ADMIN_PASSWORD must be at least 12 characters.")
    data = Credentials(email=email, username=username, password=password, role=Role.ADMIN)
    normalized_email = str(data.email).lower()
    normalized_username = data.username.lower() if data.username else None
    with SessionLocal() as db:
        # Never overwrite, reset, or promote an existing account.
        existing = db.scalar(select(User).where(User.email == normalized_email))
        if existing is not None:
            if existing.role != Role.ADMIN.value:
                raise RuntimeError("SECONDARY_ADMIN_EMAIL already belongs to a non-admin account.")
            return
        if normalized_username and db.scalar(select(User.id).where(User.username == normalized_username)) is not None:
            raise RuntimeError("SECONDARY_ADMIN_USERNAME is already in use; use another username.")
        with hash_slots:
            hashed = password_hash.hash(data.password)
        db.add(User(email=normalized_email, username=normalized_username,
                    password_hash=hashed, role=Role.ADMIN.value))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            # A second app process may have created the same account concurrently.
            account = db.scalar(select(User).where(User.email == normalized_email))
            if account is None or account.role != Role.ADMIN.value:
                raise RuntimeError("Secondary administrator account conflicts with another user.") from None


def initialize_database():
    from .db_migrations import upgrade_database
    upgrade_database()
    provision_secondary_admin()

    if os.getenv("SEED_DEMO_USERS", "false").lower() == "true":
        from .seed_users import seed_demo_users
        seed_demo_users()

    # Bootstrap only when no administrator exists; never promote an old account.
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.role == Role.ADMIN.value).limit(1)) is not None:
            return
        email = os.getenv("ADMIN_EMAIL", "")
        password = os.getenv("ADMIN_PASSWORD", "")
        if not email or not password:
            raise RuntimeError("Set ADMIN_EMAIL and ADMIN_PASSWORD before first startup.")
        data = Credentials(email=email, username=os.getenv("ADMIN_USERNAME") or None, password=password, role=Role.ADMIN)
        email = data.email.lower()
        if db.scalar(select(User.id).where(User.email == email)) is not None:
            raise RuntimeError("Bootstrap admin email already belongs to a non-admin user. Choose a different email.")
        username = data.username.lower() if data.username else None
        if username and db.scalar(select(User.id).where(User.username == username)) is not None:
            raise RuntimeError("Bootstrap admin username already exists. Choose a different username.")
        db.add(User(email=email, username=username, password_hash=password_hash.hash(data.password), role=Role.ADMIN.value))
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Admission control is async, before sync dependency/threadpool work.
    app.state.request_slots = asyncio.Semaphore(bounded_int("API_MAX_IN_FLIGHT", 12, 1, 24))
    initialize_database()
    from .seed_demo import seed_demo
    seed_demo(create_if_absent=os.getenv("SEED_DEMO_EXAM", "false").lower() == "true")
    task = asyncio.create_task(exams.deadline_worker())
    payment_task = asyncio.create_task(payments.payment_reconciliation_worker())
    try:
        yield
    finally:
        task.cancel()
        payment_task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        with suppress(asyncio.CancelledError):
            await payment_task


app = FastAPI(title="Role-based Login API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def limit_in_flight(request: Request, call_next):
    # Small connection pools and sync dependencies can starve FastAPI's
    # worker threads under a burst. Queue at the async boundary instead.
    if request.url.path in {"/health", "/ready"}:
        return await call_next(request)
    async with request.app.state.request_slots:
        return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/auth/") or request.url.path == "/admin/security-settings":
        # Pydantic includes raw input (including password/PII) in validation errors.
        # Only return the field and message, not the input or exception context.
        fields = {"username": "Username", "name": "Full name", "email": "Email",
                  "phone": "Phone", "password": "Password", "country": "Country",
                  "state": "State / region", "otp": "Verification code", "captcha_token": "Human verification"}
        details = []
        for error in exc.errors():
            field = next((part for part in error["loc"] if part in fields), None)
            message = error["msg"].removeprefix("Value error, ")
            if error["type"] == "extra_forbidden":
                message = "Unexpected signup field."
            elif field:
                message = f"{fields[field]}: {message}"
            details.append({"loc": ["body", field] if field else ["body"],
                            "msg": message, "type": error["type"]})
        return JSONResponse({"detail": details}, status_code=422)
    if request.url.path.startswith(("/staff/exam-sets", "/admin/catalogue/courses")):
        # Do not reflect uploaded image payloads or other untrusted input.
        return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]}
                                        for e in exc.errors()]}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(PoolTimeout)
async def pool_unavailable(request: Request, exc: PoolTimeout):
    return JSONResponse({"detail": "The exam service is busy. Please retry."}, status_code=503)


def verify_origin(request: Request):
    origin = request.headers.get("origin")
    if origin is not None and origin != FRONTEND_ORIGIN:
        raise HTTPException(403, "Request origin is not allowed.")


def get_db():
    with SessionLocal() as db:
        yield db


def session_now() -> int:
    return int(time.time())


def make_token(user_id: int, session_version: int, session_id: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(seconds=SESSION_MAX_SECONDS),
         "sv": session_version, "jti": session_id},
        JWT_SECRET, algorithm="HS256",
    )


def session_claims(request: Request):
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Please log in.")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"],
                             options={"require": ["sub", "exp", "iat", "jti", "sv"]})
        user_id = int(payload["sub"])
        session_id = payload["jti"]
        if not isinstance(session_id, str) or len(session_id) != 32:
            raise ValueError("Invalid session identifier")
        return user_id, session_id, payload["sv"]
    except (InvalidTokenError, KeyError, ValueError, TypeError):
        raise HTTPException(401, "Session expired. Please log in.") from None


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    user_id, session_id, version = session_claims(request)
    user = db.get(User, user_id)
    now = session_now()
    session = db.get(LoginSession, session_id)
    if (not user or version != user.session_version or session is None
            or session.user_id != user_id or session.expires_at <= now
            or session.last_activity_at <= now - IDLE_TIMEOUT_SECONDS):
        raise HTTPException(401, "Session expired. Please log in.")
    # Reading protected data, including automated polling, is not human activity.
    request.state.login_session = session
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != Role.ADMIN.value:
        raise HTTPException(403, "Administrator access required.")
    return user


def set_session_cookie(response: Response, user_id: int, session_version: int, session_id: str):
    response.set_cookie(COOKIE_NAME, make_token(user_id, session_version, session_id), httponly=True,
                        secure=COOKIE_SECURE, samesite="lax", max_age=SESSION_MAX_SECONDS, path="/")


def session_status(session: LoginSession):
    return {"remaining_seconds": max(0, min(session.expires_at, session.last_activity_at + IDLE_TIMEOUT_SECONDS) - session_now()),
            "idle_timeout_seconds": IDLE_TIMEOUT_SECONDS}


class SessionActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # A throttled browser may send its most recent genuine input a few seconds later.
    # This can only make the recorded activity older, never extend beyond server time.
    elapsed_seconds: int = Field(default=0, ge=0, le=15)


@app.get("/auth/session")
def get_session_status(request: Request, user: User = Depends(require_user)):
    return session_status(request.state.login_session)


@app.post("/auth/activity", dependencies=[Depends(verify_origin)])
def refresh_activity(data: SessionActivity, request: Request, user: User = Depends(require_user),
                     db: Session = Depends(get_db)):
    session = request.state.login_session
    now = session_now()
    # Atomic conditional update: neither concurrent activity nor a stale tab can
    # resurrect an expired/revoked session or move its last activity backwards.
    updated = db.execute(update(LoginSession).where(
        LoginSession.id == session.id, LoginSession.user_id == user.id,
        LoginSession.expires_at > now, LoginSession.last_activity_at > now - IDLE_TIMEOUT_SECONDS
    ).values(last_activity_at=case(
        (LoginSession.last_activity_at < now - data.elapsed_seconds, now - data.elapsed_seconds),
        else_=LoginSession.last_activity_at
    )).returning(LoginSession.last_activity_at, LoginSession.expires_at)
      .execution_options(synchronize_session=False)).first()
    if updated is None:
        db.rollback()
        raise HTTPException(401, "Session expired. Please log in.")
    db.commit()
    return {"remaining_seconds": max(0, min(updated.expires_at, updated.last_activity_at + IDLE_TIMEOUT_SECONDS) - session_now()),
            "idle_timeout_seconds": IDLE_TIMEOUT_SECONDS}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def readiness():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable.")
    return {"status": "ready"}


@app.get("/auth/countries")
def signup_countries():
    return country_options()


@app.get("/auth/countries/{country}/states")
def signup_states(country: str):
    if country not in COUNTRIES:
        raise HTTPException(404, "Country not found.")
    return state_options(country)


@app.post("/auth/register", response_model=UserOut, status_code=201, dependencies=[Depends(verify_origin)])
def register(data: Registration, request: Request, db: Session = Depends(get_db)):
    otp, captcha = security.settings()
    security.rate_limit("signup_ip", security.source_ip(request), 100, 300)
    security.verify_captcha(captcha, data.captcha_token, "signup")
    security.rate_limit("signup_email", data.email.lower(), 10, 300)
    with hash_slots:
        hashed = password_hash.hash(data.password)
    if otp:
        security.consume_code(db, data.email.lower(), data.otp, "signup")
    user = User(
        email=data.email.lower(), username=data.username.lower(), name=data.name,
        email_verified_at=datetime.now(timezone.utc) if otp else None,
        phone=data.phone, country=data.country, state=data.state,
        password_hash=hashed, role=Role.STUDENT.value,
    )
    db.add(user)
    try:
        db.flush()
        record_activity(db, user, "create", "user", user.id, f'Created student account "{user.email}" via signup.')
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email or username already exists.")
    db.refresh(user)
    security.audit("signup_created", user.id)
    # Registration never replaces an existing session; sign in separately.
    return user_out(user)


@app.post("/auth/login", response_model=UserOut, dependencies=[Depends(verify_origin)])
def login(data: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    _, captcha = security.settings()
    security.rate_limit("login_ip", security.source_ip(request), 200, 300)
    security.verify_captcha(captcha, data.captcha_token, "login")
    identifier = data.identifier.strip().lower()
    match = User.email == identifier if "@" in identifier else User.username == identifier
    user = db.scalar(select(User).where(match))
    # Copy the values and release the DB connection before expensive hashing.
    result = user_out(user) if user else None
    stored_hash = user.password_hash if user else dummy_hash
    session_version = user.session_version if user else 0
    rate_identity = f"user:{user.id}" if user else f"unknown:{identifier}"
    db.rollback()
    security.rate_limit("login_account", rate_identity, 5, 300)
    with hash_slots:
        valid_password = password_hash.verify(data.password, stored_hash)
    if not result or not valid_password or (data.role is not None and result.role != data.role):
        security.audit("login_failed")
        raise HTTPException(401, "Incorrect username, email or password.")
    security.clear_rate("login_account", rate_identity, 300)
    # Recheck after password hashing so a concurrent password/role change cannot issue a stale login.
    account = db.scalar(select(User).where(User.id == result.id).with_for_update())
    if account is None or account.session_version != session_version:
        raise HTTPException(401, "Account changed. Please log in again.")
    now = session_now()
    db.execute(delete(LoginSession).where(or_(
        LoginSession.expires_at <= now,
        (LoginSession.user_id == account.id) & (LoginSession.last_activity_at <= now - IDLE_TIMEOUT_SECONDS)
    )))
    session_id = uuid4().hex
    db.add(LoginSession(id=session_id, user_id=account.id, last_activity_at=now, expires_at=now + SESSION_MAX_SECONDS))
    db.commit()
    set_session_cookie(response, result.id, session_version, session_id)
    return result


@app.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(require_user)):
    return user_out(user)


@app.post("/auth/logout", dependencies=[Depends(verify_origin)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user_id, session_id, _ = session_claims(request)
    except HTTPException:
        pass  # Already signed out or expired; still clear the cookie.
    else:
        db.execute(delete(LoginSession).where(LoginSession.id == session_id, LoginSession.user_id == user_id))
        db.commit()
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=COOKIE_SECURE, samesite="lax")
    return {"message": "Logged out."}


class AdminUserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    username: str | None = Field(default=None, min_length=3, max_length=64,
                                 pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    role: Role
    password: str | None = Field(default=None, min_length=12, max_length=128)


@app.get("/admin/users", response_model=list[UserOut])
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    role_rank = case((User.role == "admin", 0), (User.role == "teacher", 1), else_=2)
    return [user_out(user) for user in db.scalars(
        select(User).order_by(role_rank, User.email, User.id))]


@app.post("/admin/users", response_model=UserOut, status_code=201, dependencies=[Depends(verify_origin)])
def create_user(data: Credentials, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    with hash_slots:
        hashed = password_hash.hash(data.password)
    user = User(email=data.email.lower(), username=data.username.lower() if data.username else None, password_hash=hashed, role=data.role.value)
    db.add(user)
    try:
        db.flush()
        record_activity(db, admin, "create", "user", user.id, f'Created {user.role} account "{user.email}".')
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email or username already exists.")
    db.refresh(user)
    return user_out(user)


@app.put("/admin/users/{user_id}", response_model=UserOut, dependencies=[Depends(verify_origin)])
def update_user(user_id: int, data: AdminUserUpdate, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)):
    # Serialize changes to role and last-admin checks across concurrent editors.
    administrators = list(db.scalars(
        select(User).where(User.role == Role.ADMIN.value).order_by(User.id).with_for_update()))
    account = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not account:
        raise HTTPException(404, "Account not found.")
    if account.id == admin.id and data.role.value != Role.ADMIN.value:
        raise HTTPException(409, "You cannot remove your own administrator access.")
    if account.role == Role.ADMIN.value and data.role.value != Role.ADMIN.value and len(administrators) <= 1:
        raise HTTPException(409, "Cannot remove the last administrator.")
    email = str(data.email).strip().lower()
    username = data.username.strip().lower() if data.username else None
    if not username:
        username = None
    if db.scalar(select(User.id).where(User.email == email, User.id != account.id)) is not None:
        raise HTTPException(409, "An account with this email already exists.")
    if username and db.scalar(select(User.id).where(User.username == username, User.id != account.id)) is not None:
        raise HTTPException(409, "An account with this username already exists.")
    if account.id == admin.id and data.password:
        raise HTTPException(409, "Use your own password-change flow to update your password.")
    changed = (account.email != email or account.username != username or account.role != data.role.value)
    if data.password:
        with hash_slots:
            account.password_hash = password_hash.hash(data.password)
        changed = True
    if changed:
        # Capture the administrator's identity before a possible self-edit.
        record_activity(db, admin, "edit", "user", account.id,
                        f'Edited account {renamed(account.email, email)}; role {account.role} → {data.role.value}; '
                        f'username {account.username or "—"} → {username or "—"}; '
                        f'password {"replaced" if data.password else "unchanged"}.')
    account.email, account.username, account.role = email, username, data.role.value
    if changed:
        account.session_version += 1  # Invalidate existing sessions for the edited account.
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email or username already exists.")
    db.refresh(account)
    return user_out(account)


@app.delete("/admin/users/{user_id}", status_code=204, dependencies=[Depends(verify_origin)])
def delete_user(user_id: int, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)):
    from .exams import Exam, ExamAttempt
    from .catalogue import Enrollment
    from .payments import PaymentOrder
    administrators = list(db.scalars(
        select(User).where(User.role == Role.ADMIN.value).order_by(User.id).with_for_update()))
    account = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not account:
        raise HTTPException(404, "Account not found.")
    if account.id == admin.id:
        raise HTTPException(409, "You cannot delete your own account.")
    if account.role == Role.ADMIN.value and len(administrators) <= 1:
        raise HTTPException(409, "Cannot delete the last administrator.")
    # Do not cascade deletion into exam attempts, authored exams or course enrolments.
    if (db.scalar(select(Exam.id).where(Exam.created_by_id == user_id).limit(1)) is not None
        or db.scalar(select(ExamAttempt.id).where(ExamAttempt.student_id == user_id).limit(1)) is not None
        or db.scalar(select(Enrollment.student_id).where(Enrollment.student_id == user_id).limit(1)) is not None
        or db.scalar(select(PaymentOrder.id).where(PaymentOrder.student_id == user_id).limit(1)) is not None):
        raise HTTPException(409, "This account has exam or enrollment history and cannot be deleted.")
    record_activity(db, admin, "delete", "user", account.id, f'Deleted {account.role} account "{account.email}".')
    # Explicitly remove sessions as well as the FK cascade (SQLite test DBs may omit FK checks).
    db.execute(delete(LoginSession).where(LoginSession.user_id == account.id))
    db.delete(account)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This account has related records and cannot be deleted.")


from .audit_trail import record_activity, renamed, router as audit_router
from . import exams, authoring, security, catalogue, payments, payment_finance, exam_workbooks
app.include_router(security.router)
app.include_router(exams.router)
app.include_router(authoring.router)

app.include_router(catalogue.router)
app.include_router(payments.router)
app.include_router(payment_finance.router)

app.include_router(audit_router)
