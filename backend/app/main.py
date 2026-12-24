import os
import asyncio
from contextlib import suppress
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from enum import Enum

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pydantic import AliasChoices, BaseModel, EmailStr, Field
from sqlalchemy import (
    CheckConstraint, DateTime, Integer, String, create_engine, func, select,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

DATABASE_URL = os.environ["DATABASE_URL"]
JWT_SECRET = os.environ["JWT_SECRET"]
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters long.")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE_NAME = "login_session"

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)
password_hash = PasswordHash.recommended()
dummy_hash = password_hash.hash("not-a-real-user-password")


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
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, server_default="student")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Credentials(BaseModel):
    email: EmailStr
    username: str | None = Field(default=None, min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    password: str = Field(min_length=8, max_length=128)
    role: Role


class LoginRequest(BaseModel):
    # Backward compatible with API callers that previously sent email.
    identifier: str = Field(min_length=1, max_length=320, validation_alias=AliasChoices("identifier", "username", "email"))
    password: str = Field(min_length=1, max_length=128)
    role: Role


class UserOut(BaseModel):
    id: int
    email: EmailStr
    username: str | None = None
    role: Role


def user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, username=user.username, role=user.role)


def initialize_database():
    from .db_migrations import upgrade_database
    upgrade_database()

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
    initialize_database()
    if os.getenv("SEED_DEMO_EXAM", "false").lower() == "true":
        from .seed_demo import seed_demo
        seed_demo()
    task = asyncio.create_task(exams.deadline_worker())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Role-based Login API", version="2.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type"],
)


def verify_origin(request: Request):
    origin = request.headers.get("origin")
    if origin is not None and origin != FRONTEND_ORIGIN:
        raise HTTPException(403, "Request origin is not allowed.")


def get_db():
    with SessionLocal() as db:
        yield db


def make_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(hours=12)},
        JWT_SECRET, algorithm="HS256",
    )


def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Please log in.")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], options={"require": ["sub", "exp", "iat"]})
        user_id = int(payload["sub"])
    except (InvalidTokenError, KeyError, ValueError, TypeError):
        raise HTTPException(401, "Session expired. Please log in.")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(401, "User no longer exists.")
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != Role.ADMIN.value:
        raise HTTPException(403, "Administrator access required.")
    return user


def set_session_cookie(response: Response, user_id: int):
    response.set_cookie(COOKIE_NAME, make_token(user_id), httponly=True,
                        secure=COOKIE_SECURE, samesite="lax", max_age=43200, path="/")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/auth/login", response_model=UserOut, dependencies=[Depends(verify_origin)])
def login(data: LoginRequest, response: Response, db: Session = Depends(get_db)):
    identifier = data.identifier.strip().lower()
    match = User.email == identifier if "@" in identifier else User.username == identifier
    user = db.scalar(select(User).where(match))
    valid_password = password_hash.verify(data.password, user.password_hash if user else dummy_hash)
    if not user or not valid_password or user.role != data.role.value:
        raise HTTPException(401, "Incorrect username, email, password or role.")
    set_session_cookie(response, user.id)
    return user_out(user)


@app.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(require_user)):
    return user_out(user)


@app.post("/auth/logout", dependencies=[Depends(verify_origin)])
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=COOKIE_SECURE, samesite="lax")
    return {"message": "Logged out."}


@app.get("/admin/users", response_model=list[UserOut])
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [user_out(user) for user in db.scalars(select(User).order_by(User.id))]


@app.post("/admin/users", response_model=UserOut, status_code=201, dependencies=[Depends(verify_origin)])
def create_user(data: Credentials, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = User(email=data.email.lower(), username=data.username.lower() if data.username else None, password_hash=password_hash.hash(data.password), role=data.role.value)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email or username already exists.")
    db.refresh(user)
    # Do not replace the administrator's session with the new user's session.
    return user_out(user)


from . import exams, authoring
app.include_router(exams.router)
app.include_router(authoring.router)
