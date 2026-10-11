"""Guard legacy maintenance before it can execute SQLite-specific SQL or writes."""


def require_sqlite(engine) -> None:
    if engine.dialect.name != "sqlite":
        raise RuntimeError("This legacy maintenance tool only supports SQLite; PostgreSQL schema changes require Alembic")
