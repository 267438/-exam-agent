"""Read-only PostgreSQL readiness validation. Schema changes belong to Alembic."""

from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text


def alembic_config() -> Config:
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    return config


def validate_schema_version(engine) -> None:
    if engine.dialect.name != "postgresql":
        raise RuntimeError("PostgreSQL schema validation requires PostgreSQL")
    expected = set(ScriptDirectory.from_config(alembic_config()).get_heads())
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
        actual = set(MigrationContext.configure(connection).get_current_heads())
    if actual != expected:
        raise RuntimeError("PostgreSQL schema is not at Alembic HEAD; run python -m alembic upgrade head with the migration account")
