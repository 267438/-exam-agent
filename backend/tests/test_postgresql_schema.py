"""Real PostgreSQL schema, publishing, readiness and privilege regression.

Run from backend: python tests/test_postgresql_schema.py
Uses a unique temporary database, never the application database.
"""

from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["APP_ENV"] = "development"
os.environ["AUTH_SECRET_KEY"] = "postgresql-schema-test-secret"
os.environ["LLM_API_KEY"] = "not-called"

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, DBAPIError
from sqlalchemy.orm import Session

from app.core.business_clock import business_today
from app.core.config import Settings, validate_config
from app.core.model_base import Base
from app.core.schema_version import validate_schema_version
import app.models
from app.models.ai_learning import AiLearningChunk, AiLearningReview, PUBLIC_OWNER
from app.models.custom_course import CustomCourse, CustomCourseLesson
from app.models.custom_course_recall import CustomCourseRecall
from app.models.exam_learning import ExamPlan
from app.repositories.custom_course_repository import CustomCourseRepository
from scripts.ingest_ai_learning import upsert_chunks, delete_public_chunks
from tests.postgresql_fixture import temporary_postgresql, upgrade, application_role


class PostgreSQLSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = temporary_postgresql()
        cls.engine = cls.fixture.__enter__()
        cls.addClassCleanup(cls.fixture.__exit__, None, None, None)
        # Empty/unversioned PostgreSQL fails before any application write.
        with cls.engine.connect() as conn:
            assert inspect(conn).get_table_names() == []
        try:
            validate_schema_version(cls.engine)
        except RuntimeError:
            pass
        else:
            raise AssertionError("unversioned PostgreSQL accepted")
        upgrade(cls.engine)
        upgrade(cls.engine)

    def test_baseline_matches_metadata(self):
        validate_schema_version(self.engine)
        with self.engine.connect() as conn:
            self.assertEqual(set(inspect(conn).get_table_names()), set(Base.metadata.tables) | {"alembic_version"})
            self.assertEqual(compare_metadata(MigrationContext.configure(conn), Base.metadata), [])
            self.assertEqual(conn.scalar(text("SHOW timezone")), "UTC")
        self.assertEqual(len(Base.metadata.tables), 22)
        self.assertEqual(list(AiLearningChunk.__table__.c.owner_user_id.foreign_keys), [])

    def test_metadata_import_does_not_load_configuration(self):
        result = subprocess.run([sys.executable, "-c", "import sys; import app.models; assert 'app.core.config' not in sys.modules; assert 'app.core.database' not in sys.modules"], cwd=Path(__file__).resolve().parents[1], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_partial_unique_constraints_and_foreign_key(self):
        with Session(self.engine) as db:
            def card(owner, slug="schema", anchor="same"):
                return AiLearningChunk(owner_user_id=owner, course_slug=slug, day=1, anchor=anchor, section_type="knowledge")
            db.add_all([card(PUBLIC_OWNER), card("owner-a"), card("owner-b"), card(PUBLIC_OWNER, "schema-two")])
            db.flush()
            for owner in [PUBLIC_OWNER, "owner-a"]:
                with self.assertRaises(IntegrityError):
                    with db.begin_nested():
                        db.add(card(owner))
                        db.flush()
            with self.assertRaises(IntegrityError):
                with db.begin_nested():
                    db.add(AiLearningReview(user_id="owner-a", chunk_id=2147483647, due_date="2026-10-11"))
                    db.flush()
            db.rollback()
        with Session(self.engine) as db:
            def plan(status):
                return ExamPlan(user_id="schema", confirm_key=status, status=status, content_version="1", week_start="2026-10-11", week_end="2026-10-17", confirmed_at=datetime.utcnow())
            db.add_all([plan("active"), plan("inactive"), plan("completed")])
            db.flush()
            with self.assertRaises(IntegrityError):
                with db.begin_nested():
                    duplicate = plan("active")
                    duplicate.confirm_key = "active-two"
                    db.add(duplicate)
                    db.flush()
            db.rollback()

    def test_public_publish_preserves_referenced_ids(self):
        with Session(self.engine) as db:
            card = AiLearningChunk(owner_user_id=PUBLIC_OWNER, course_slug="publish", day=1, anchor="stable", section_type="knowledge", content="old")
            db.add(card)
            db.flush()
            original = card.id
            review = AiLearningReview(user_id="reader", chunk_id=original, due_date="2026-10-11")
            db.add(review)
            db.flush()
            self.assertEqual(delete_public_chunks(db, "publish", {(1, "stable")}), 0)
            with self.assertRaisesRegex(RuntimeError, "stable"):
                delete_public_chunks(db, "publish", set())
            self.assertEqual(db.get(AiLearningChunk, original).content, "old")
            # Parsed source can reuse an existing stable identity with new content.
            from types import SimpleNamespace
            chunk = SimpleNamespace(day=1, anchor="stable", section_type="knowledge", sub_types=[], seq=1, title="new", content="new", options=[], java_code="", tags=[], is_weak=False, source_file="test.md", char_count=3)
            upsert_chunks(db, [SimpleNamespace(chunks=[chunk])], "publish")
            db.flush()
            self.assertEqual(db.get(AiLearningChunk, original).content, "new")
            self.assertEqual(review.chunk_id, original)
            db.rollback()

    def test_delete_course_with_foreign_keys(self):
        with Session(self.engine, autoflush=False) as db:
            course = CustomCourse(user_id="delete-owner")
            db.add(course)
            db.flush()
            lesson = CustomCourseLesson(user_id="delete-owner", course_id=course.id, day=1)
            recall = CustomCourseRecall(user_id="delete-owner", course_id=course.id, day=1, question_index=1, due_date="2026-10-11")
            db.add_all([lesson, recall])
            db.commit()
            repo = CustomCourseRepository(db)
            self.assertFalse(repo.delete_course("other-owner", course.id))
            self.assertTrue(repo.delete_course("delete-owner", course.id))

    def test_application_role_can_dml_but_not_ddl_or_version_write(self):
        with application_role(self.engine) as app:
            validate_schema_version(app)
            with Session(app) as db:
                db.add(CustomCourse(user_id="app-test"))
                db.flush()
                db.rollback()
            for sql in ["CREATE TABLE forbidden (id integer)", "UPDATE alembic_version SET version_num = 'bad'"]:
                with self.assertRaises(DBAPIError):
                    with app.begin() as conn:
                        conn.execute(text(sql))
            with app.connect() as conn:
                self.assertEqual(conn.execute(text("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = current_user")).one(), (False, False, False))

    def test_business_day_and_production_guard(self):
        self.assertEqual(business_today(datetime(2026, 10, 10, 16, tzinfo=timezone.utc)).isoformat(), "2026-10-11")
        self.assertEqual(business_today(datetime(2026, 10, 10, 15, 59, tzinfo=timezone.utc)).isoformat(), "2026-10-10")
        settings = Settings(app_env="production", database_url="sqlite://", _env_file=None)
        self.assertTrue(any("DATABASE_URL" in problem for problem in validate_config(settings)))
        from app.core.database import build_engine
        pooled = build_engine(self.engine.url.render_as_string(hide_password=False))
        try:
            self.assertEqual(pooled.dialect.driver, "psycopg")
            self.assertTrue(pooled.pool._pre_ping)
            self.assertEqual(pooled.pool.size(), 5)
            self.assertEqual(pooled.pool._max_overflow, 5)
            self.assertEqual(pooled.pool.timeout(), 10)
        finally:
            pooled.dispose()
        from app.core import database
        from scripts import sync_schema, rebuild_chunk_table, migrate_default_user, import_user
        with mock.patch.object(database, "engine", self.engine):
            for script in [sync_schema, rebuild_chunk_table, migrate_default_user, import_user]:
                with self.assertRaisesRegex(RuntimeError, "only supports SQLite"):
                    script.main()
        from app.services.custom_course_validate import normalize_outline, normalize_lesson
        from app.services.custom_course_errors import CustomCourseError
        from tests.test_custom_course_validate import make_outline
        outline = make_outline()
        outline["title"] = "题" * 201
        with self.assertRaises(CustomCourseError):
            normalize_outline(outline, None)
        with self.assertRaises(CustomCourseError):
            normalize_lesson({"lesson_markdown": "## " + "题" * 301})
        from app.services.ai_learning_generation_validate import normalize_generated_day
        from tests.test_generated_day_validate import good
        for field, maximum in [("topic", 400), ("stage", 100), ("difficulty", 20)]:
            raw = good()
            raw[field] = "长" * (maximum + 1)
            with self.assertRaises(ValueError):
                normalize_generated_day(raw, 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
