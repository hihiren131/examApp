"""Alembic environment for CLI and application startup."""
import os

from alembic import context
from sqlalchemy import create_engine, pool, text

config = context.config

# The model module validates JWT_SECRET on import. CLI migration requires only
# DATABASE_URL; this temporary value is never used to serve or sign sessions.
previous_secret = os.environ.get("JWT_SECRET")
if not previous_secret:
    os.environ["JWT_SECRET"] = "offline-migration-metadata-only-not-a-real-secret"
try:
    from app.main import Base
    from app.database import database_url
finally:
    if not previous_secret:
        os.environ.pop("JWT_SECRET", None)

target_metadata = Base.metadata


def migrate(connection):
    # The application and CLI use the same transaction-scoped PG lock.
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(842071248)"))
    context.configure(connection=connection, target_metadata=target_metadata,
                      compare_type=True, render_as_batch=connection.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("Initial legacy-adoption migrations require a live database. Use alembic upgrade head.")
else:
    existing = config.attributes.get("connection")
    if existing is not None:
        migrate(existing)
    else:
        engine = create_engine(database_url(), poolclass=pool.NullPool)
        try:
            with engine.begin() as connection:
                migrate(connection)
        finally:
            engine.dispose()
