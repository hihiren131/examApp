"""Use the same versioned Alembic migrations on startup and from the CLI."""
from pathlib import Path

from alembic import command
from alembic.config import Config


def upgrade_database():
    from .main import engine
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
