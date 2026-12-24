"""Database configuration shared by the API and Alembic CLI."""
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


def database_url():
    # Managed Postgres services usually provide postgresql:// (or postgres://).
    # SQLAlchemy otherwise defaults to psycopg2, which we do not install.
    url = make_url(os.environ["DATABASE_URL"])
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    return url


def bounded_int(name, default, minimum, maximum):
    value = int(os.getenv(name, str(default)))
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def application_engine():
    url = database_url()
    options = {"pool_pre_ping": True}
    if url.get_backend_name() == "postgresql":
        options.update(
            pool_size=bounded_int("DB_POOL_SIZE", 5, 1, 30),
            max_overflow=bounded_int("DB_MAX_OVERFLOW", 0, 0, 20),
            pool_timeout=bounded_int("DB_POOL_TIMEOUT", 20, 1, 60),
            pool_recycle=300,
        )
    return create_engine(url, **options)
