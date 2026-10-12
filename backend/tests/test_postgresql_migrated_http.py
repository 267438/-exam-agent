"""Imported synthetic accounts through HTTP using a PostgreSQL DML-only role.

Never reads the real SQLite file or calls a model provider.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(DATABASE_URL="sqlite://", APP_ENV="production",
                  AUTH_SECRET_KEY="synthetic-migrated-http-secret",
                  LLM_API_KEY="not-called", LLM_BASE_URL="http://127.0.0.1:1",
                  REVIEW_LLM_API_KEY="", REVIEW_LLM_BASE_URL="", REVIEW_LLM_MODEL_NAME="")

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.core import database
from app.core.config import settings
from app.services.security import hash_password
from app.services.llm_service import LLMService
import app.main as main
from scripts import postgresql_migration as migration
from tests.postgresql_fixture import temporary_postgresql, upgrade, application_role
from tests.test_postgresql_migration import create_source, make_row


class MigratedHTTPTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.source = Path(folder) / "invented-source.db"
        self.password = "Invented-test-password-2026"
        self.password_hash = hash_password(self.password)
        rows = {table.name: [] for table in migration.TABLES}
        rows["users"] = [make_row("users", id=name, display_name=name,
            password_hash=self.password_hash, is_active=1,
            is_platform_admin=0, monthly_token_quota=1000000,
            token_used_month=0, token_usage_month="2026-10")
            for name in ("fixture-owner", "fixture-other")]
        rows["custom_course"] = [make_row("custom_course", id=10,
            user_id="fixture-other", status="draft", outline="{}")]
        create_source(self.source, rows)
        self.source_hash = migration.file_sha256(self.source)
        self.admin = self.stack.enter_context(temporary_postgresql())
        upgrade(self.admin)
        report = migration.migrate(self.source, self.admin, dry_run=False)
        migration.verify(self.source, self.admin, baseline_report=report)
        app_engine = self.stack.enter_context(application_role(self.admin))
        factory = sessionmaker(bind=app_engine, autoflush=False, autocommit=False)
        for module in (database, main):
            self.stack.enter_context(patch.object(module, "SessionLocal", factory))
            self.stack.enter_context(patch.object(module, "engine", app_engine))
        self.stack.enter_context(patch.object(settings, "database_url",
            app_engine.url.render_as_string(hide_password=False)))
        for method in ("chat_completion", "chat_completion_stream"):
            self.stack.enter_context(patch.object(LLMService, method,
                side_effect=AssertionError("Unexpected model call")))
        # Lifespan exercises read-only schema validation under the restricted role.
        self.client = self.stack.enter_context(TestClient(main.create_app()))

    def login(self, user="fixture-owner"):
        response = self.client.post("/api/auth/login", json={
            "username": user, "password": self.password})
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json()["token"]}

    def digest(self):
        hashes = {}
        with self.admin.connect() as connection:
            for table in migration.TABLES:
                rows = [tuple(row) for row in connection.execute(
                    select(table).order_by(*table.primary_key.columns))]
                hashes[table.name] = hashlib.sha256(json.dumps(rows,
                    default=str, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return hashes

    def assert_source_unchanged(self):
        self.assertEqual(migration.file_sha256(self.source), self.source_hash)

    def test_migrated_password_auth_and_hash_preserved(self):
        self.assertEqual(self.client.get("/api/today").status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json={
            "username": "fixture-owner", "password": "incorrect"}).status_code, 401)
        headers = self.login()
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 200)
        with self.admin.connect() as connection:
            users = migration.Base.metadata.tables["users"]
            self.assertTrue(all(value == self.password_hash for value in
                connection.scalars(select(users.c.password_hash))))
        self.assert_source_unchanged()

    def test_today_readonly_and_private_course_ownership(self):
        headers = self.login()
        before = self.digest()
        for _ in range(2):
            self.assertEqual(self.client.get("/api/today", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/ai-learning/courses", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/custom-courses/10", headers=headers).status_code, 404)
        self.assertEqual(self.digest(), before)
        self.assert_source_unchanged()

    def test_restricted_role_ordinary_insert_sequence_and_profile_isolation(self):
        owner = self.login()
        other = self.login("fixture-other")
        response = self.client.put("/api/profile/", headers=owner,
                                   json={"target_exam": "invented-exam"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user_id"], "fixture-owner")
        self.assertEqual(response.json()["id"], 1)
        self.assertIsNone(self.client.get("/api/profile/", headers=other).json())
        self.assertEqual(self.client.put("/api/profile/", headers=owner,
            json={"target_exam": "x" * 51}).status_code, 422)
        self.assert_source_unchanged()


if __name__ == "__main__":
    unittest.main()
