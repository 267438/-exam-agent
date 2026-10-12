"""Isolated PostgreSQL databases; never default to the application DATABASE_URL.

TEST_DATABASE_URL is an explicit bootstrap admin URL (usually the postgres database).
The optional ignored local migration file supplies it for this machine only.
"""

from contextlib import contextmanager
from pathlib import Path
import os
import secrets
import uuid

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

BACKEND = Path(__file__).resolve().parents[1]


def bootstrap_url():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        local = BACKEND.parent / ".env.postgresql-migration.local"
        if local.exists():
            value = dotenv_values(local).get("TEST_DATABASE_URL")
    if not value:
        raise RuntimeError("TEST_DATABASE_URL is required; no production URL fallback")
    url = make_url(value)
    if url.get_backend_name() != "postgresql":
        raise RuntimeError("TEST_DATABASE_URL must use PostgreSQL")
    return url.set(drivername="postgresql+psycopg")


def isolated_engine(url):
    return create_engine(url, poolclass=NullPool,
                         connect_args={"connect_timeout": 10, "options": "-c timezone=UTC"})


def upgrade(engine):
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


@contextmanager
def temporary_postgresql():
    admin_url = bootstrap_url()
    name = "exam_agent_test_" + uuid.uuid4().hex
    admin = isolated_engine(admin_url).execution_options(isolation_level="AUTOCOMMIT")
    created = False
    engine = None
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        created = True
        engine = isolated_engine(admin_url.set(database=name))
        yield engine
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            with admin.connect() as connection:
                # FORCE affects only the uniquely named database created by this invocation.
                connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@contextmanager
def application_role(engine):
    """An isolated least-privilege role, usable only in this test database."""
    role = "exam_agent_test_app_" + uuid.uuid4().hex
    password = secrets.token_urlsafe(36)
    created = False
    app = None
    try:
        with engine.begin() as connection:
            # Identifiers and password originate here; no user text is interpolated.
            connection.execute(text(f'CREATE ROLE "{role}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD \'{password}\''))
        created = True
        with engine.begin() as connection:
            connection.execute(text(f'GRANT CONNECT ON DATABASE "{engine.url.database}" TO "{role}"'))
            connection.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role}"'))
            connection.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"'))
            connection.execute(text(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role}"'))
            connection.execute(text(f'REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM "{role}"'))
        app = isolated_engine(engine.url.set(username=role, password=password))
        yield app
    finally:
        if app is not None:
            app.dispose()
        if created:
            with engine.begin() as connection:
                connection.execute(text(f'DROP OWNED BY "{role}"'))
                connection.execute(text(f'DROP ROLE "{role}"'))
