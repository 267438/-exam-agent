"""Validate PostgreSQL HEAD or align explicit temporary SQLite compatibility tests."""
from pathlib import Path
import os
import tempfile
from sqlalchemy import inspect, text


def align_test_schema(engine):
    if engine.dialect.name == "postgresql":
        from tests.business_fixture import prepare_database
        prepare_database(engine)
        return
    if engine.dialect.name != "sqlite":
        raise AssertionError("Unsupported test database")
    if os.environ.get("TEST_DATABASE_MODE") != "sqlite-legacy":
        raise AssertionError("SQLite compatibility requires explicit sqlite-legacy mode")
    path = Path(engine.url.database).resolve()
    if not path.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise AssertionError("Refusing to alter a non-temporary SQLite database")
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table in ("ai_learning_generated_day", "custom_course", "custom_course_lesson"):
            columns = {c["name"] for c in inspector.get_columns(table)}
            if "generation_version" not in columns:
                connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN generation_version INTEGER NOT NULL DEFAULT 0'))
            if "execution_token" not in columns:
                connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN execution_token VARCHAR(36)'))
        if "llm_usage_event" in inspector.get_table_names():
            if "call_id" not in {c["name"] for c in inspector.get_columns("llm_usage_event")}:
                connection.execute(text('ALTER TABLE llm_usage_event ADD COLUMN call_id VARCHAR(36)'))
            connection.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_llm_usage_event_call_id ON llm_usage_event(call_id)'))
