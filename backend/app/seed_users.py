"""Explicitly opt-in local demo accounts. Never enable in production."""
import logging

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from .main import COOKIE_SECURE, SessionLocal, User, password_hash

DEMO_USERS = (
    ("admin", "password@1234", "admin"),
    ("teacher1", "test@1234", "teacher"),
    ("teacher2", "test@1234", "teacher"),
    ("ravi", "test", "student"),
    ("neha", "test", "student"),
    ("sunil", "test", "student"),
)


def seed_demo_users():
    """Seed each missing account, preserving existing credentials and roles."""
    if COOKIE_SECURE:
        raise RuntimeError("Demo credentials cannot be seeded in secure-cookie mode.")
    logger = logging.getLogger(__name__)
    logger.warning("Demo accounts are enabled. Use only in an isolated local development database.")
    with SessionLocal() as db:
        for username, password, role in DEMO_USERS:
            email = f"{username}@example.com"
            if db.scalar(select(User.id).where(or_(User.username == username, User.email == email))) is not None:
                logger.info("Demo account %s already exists or conflicts; unchanged.", username)
                continue
            db.add(User(username=username, email=email, role=role, password_hash=password_hash.hash(password)))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                logger.warning("Demo account %s conflicts with an existing account; unchanged.", username)


if __name__ == "__main__":
    from .db_migrations import upgrade_database
    upgrade_database()
    seed_demo_users()
