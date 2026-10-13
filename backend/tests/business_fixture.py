"""Disposable business regression database, migrated before application imports.

PostgreSQL is the default. TEST_DATABASE_MODE=sqlite-legacy explicitly selects
a synthetic, temporary compatibility database; neither mode reads a real DB.
"""
import atexit
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import re
import sys
import tempfile

from sqlalchemy import create_engine, text

from tests.postgresql_fixture import application_role, temporary_postgresql, upgrade

_stack = ExitStack()
_admin = None
_configured = False
_cleanup_failed = False
LEARNER = "fixture_learner"


def _cleanup():
    global _cleanup_failed
    module = sys.modules.get("app.core.database")
    try:
        try:
            if module is not None:
                module.engine.dispose()
        finally:
            # ExitStack attempts every registered resource even if one fails.
            _stack.close()
    except BaseException:
        _cleanup_failed = True
        raise


def _exit_cleanup():
    global _cleanup_failed
    try:
        _cleanup()
    except BaseException:
        _cleanup_failed = True
    if _cleanup_failed:
        # Python ignores exceptions raised by atexit handlers. Make a failed
        # teardown fail the test process without exposing driver diagnostics.
        try:
            print("Isolated regression cleanup failed", file=sys.stderr, flush=True)
            sys.stdout.flush()
        finally:
            os._exit(1)


atexit.register(_exit_cleanup)


def configure_database(*, public_days=0, learner=False):
    global _admin, _configured
    if _configured:
        raise RuntimeError("One business fixture per test process")
    if "app.core.config" in sys.modules or "app.core.database" in sys.modules:
        raise RuntimeError("Configure the fixture before application imports")
    mode = os.environ.get("TEST_DATABASE_MODE", "postgresql")
    os.environ.update(APP_ENV="production", AUTH_SECRET_KEY="isolated-business-test-" + "x" * 48,
                      LLM_API_KEY="test-only", LLM_BASE_URL="http://127.0.0.1:9/v1",
                      LLM_MODEL_NAME="test-only", REVIEW_LLM_BASE_URL="",
                      REVIEW_LLM_API_KEY="", REVIEW_LLM_MODEL_NAME="",
                      DB_POOL_SIZE="5", DB_MAX_OVERFLOW="5", DB_POOL_TIMEOUT_SECONDS="10")
    try:
        if mode == "postgresql":
            _admin = _stack.enter_context(temporary_postgresql())
            upgrade(_admin)
            app = _stack.enter_context(application_role(_admin))
            os.environ["DATABASE_URL"] = app.url.render_as_string(hide_password=False)
        elif mode == "sqlite-legacy":
            directory = _stack.enter_context(tempfile.TemporaryDirectory(prefix="exam_agent_legacy_test_"))
            os.environ.update(DATABASE_URL="sqlite:///" + (Path(directory) / "test.db").as_posix(),
                              APP_ENV="development")
        else:
            raise RuntimeError("TEST_DATABASE_MODE must be postgresql or sqlite-legacy")
        import app.models  # register the model metadata, never a real DB
        from app.core.database import Base, engine
        if mode == "sqlite-legacy":
            Base.metadata.create_all(engine)
            engine.echo = False
        prepare_database(engine)
        _configured = True
        if public_days:
            seed_public_days(public_days, learner=learner)
    except BaseException:
        try:
            _cleanup()
        except BaseException:
            raise RuntimeError("Isolated regression cleanup failed") from None
        raise


def prepare_database(engine):
    if engine.dialect.name == "postgresql":
        if _admin is None or engine.url.database != _admin.url.database:
            raise RuntimeError("Not this invocation's isolated database")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20261012_0001"
    elif engine.dialect.name != "sqlite" or os.environ.get("TEST_DATABASE_MODE") != "sqlite-legacy":
        raise RuntimeError("Unexpected regression database")


def reset_database(engine):
    """Admin DML reset, restricted to our UUID database; preserve Alembic HEAD."""
    prepare_database(engine)
    from app.core.model_base import Base
    if engine.dialect.name == "postgresql":
        if not re.fullmatch(r"exam_agent_test_[0-9a-f]{32}", _admin.url.database or ""):
            raise RuntimeError("Unsafe reset database name")
        names = ", ".join('"' + table.name + '"' for table in Base.metadata.sorted_tables)
        with _admin.begin() as connection:
            connection.execute(text("SET LOCAL lock_timeout = '10s'"))
            connection.execute(text("TRUNCATE " + names + " RESTART IDENTITY CASCADE"))
    else:
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())


def seed_public_days(last_day, *, learner=False):
    from app.core.database import SessionLocal
    from app.models.user import User
    from app.services.public_course_catalog import get_course
    from scripts.ingest_ai_learning import parse_all, resolve_docs_dir, upsert_chunks, upsert_course_row
    spec = get_course("agent-learning")
    docs, paths = parse_all(resolve_docs_dir(None, spec), spec)
    docs = [doc for doc in docs if 1 <= doc.day <= last_day]
    if {doc.day for doc in docs} != set(range(1, last_day + 1)):
        raise RuntimeError("Required read-only public course assets are missing")
    with SessionLocal() as db:
        upsert_course_row(db, spec)
        upsert_chunks(db, docs, spec.slug)
        if learner:
            db.add(User(id=LEARNER, display_name="Synthetic learner", password_hash="unused"))
        db.commit()
        if learner:
            from app.services.ai_learning_service import ai_learning_service
            ai_learning_service.ensure_user_seeded(db, LEARNER)
            db.commit()


@contextmanager
def legacy_sqlite_database(*, mode):
    """Explicit synthetic compatibility test for SQLite-only maintenance CLIs."""
    if mode != "sqlite-legacy":
        raise RuntimeError("Explicit sqlite-legacy mode required")
    from app.core.model_base import Base
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        yield engine
    finally:
        engine.dispose()
