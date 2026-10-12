"""Launcher preparation: PostgreSQL validates HEAD, legacy SQLite repairs columns."""

from app.core.config import settings, validate_config
from app.core.database import engine


def main() -> int:
    errors = validate_config(settings)
    if errors:
        raise RuntimeError("Missing configuration: " + ", ".join(errors))
    if engine.dialect.name == "postgresql":
        from app.core.schema_version import validate_schema_version

        validate_schema_version(engine)
        print("[OK] PostgreSQL Alembic HEAD validated (read-only)")
        return 0
    from scripts.sync_schema import main as sync

    return sync()


if __name__ == "__main__":
    raise SystemExit(main())
