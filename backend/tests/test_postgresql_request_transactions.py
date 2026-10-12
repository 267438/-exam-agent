"""Real PostgreSQL: request context releases its sole pool connection before LLM.

All model calls are stubs; each run creates and removes its own test database.
"""

import asyncio
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

for output in (sys.stdout, sys.stderr):
    if hasattr(output, "reconfigure"):
        output.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["APP_ENV"] = "production"
os.environ["AUTH_SECRET_KEY"] = "request-transaction-test"
os.environ["LLM_API_KEY"] = "not-called"

from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api import chat, exam, plan, review
from app.core.usage_context import UsageAccountingError, get_usage_scope
from app.models.user import User
from app.models.user_profile import UserProfile
from app.models.wrong_question import WrongQuestion
from app.schemas.chat_schema import ChatRequest
from app.schemas.exam_schema import CoachInput
from app.schemas.plan_schema import PlanGenerateRequest
from app.schemas.review_schema import ReviewAnalyzeRequest
from app.services import router_service
from app.services.plan_service import plan_service
from app.services.review_service import review_service
from tests.postgresql_fixture import temporary_postgresql, upgrade


class RequestTransactionTests(unittest.TestCase):
    USER = "transaction-reader"

    @classmethod
    def setUpClass(cls):
        fixture = temporary_postgresql()
        isolated = fixture.__enter__()
        cls.addClassCleanup(fixture.__exit__, None, None, None)
        upgrade(isolated)
        cls.engine = create_engine(isolated.url, pool_size=1, max_overflow=0,
                                   pool_timeout=1, connect_args={"options": "-c timezone=UTC"})
        cls.addClassCleanup(cls.engine.dispose)
        with Session(cls.engine) as db:
            db.add(User(id=cls.USER, password_hash="test-only", display_name="reader"))
            db.commit()

    def setUp(self):
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.user = self.db.get(User, self.USER)
        self.assertTrue(self.db.in_transaction())

    def assert_released(self):
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(self.engine.pool.checkedout(), 0)
        # A model wait can obtain another connection even with a one-connection pool.
        with self.engine.connect() as conn:
            self.assertEqual(conn.scalar(text("SELECT 1")), 1)

    def context(self, *args, **kwargs):
        self.db.query(User).filter(User.id == self.USER).one()
        return {"knowledge_block": "test", "history": [], "display_name": "reader"}

    def test_chat_releases_context_before_model(self):
        def respond(*args):
            self.assert_released()
            return "answer"
        with mock.patch.object(router_service, "prepare_context", side_effect=self.context), \
             mock.patch.object(router_service.orchestrator, "dispatch", side_effect=respond):
            result = asyncio.run(chat.chat(ChatRequest(message="test"), self.user, self.db))
        self.assertEqual(result.reply, "answer")

    def test_sse_releases_before_return_and_never_reopens_during_iteration(self):
        def stream(*args):
            self.assert_released()
            self.assertEqual(get_usage_scope().user_id, self.USER)
            yield "answer"
            self.assert_released()
            self.assertEqual(get_usage_scope().purpose, "chat")
        with mock.patch.object(chat, "prepare_context", side_effect=self.context), \
             mock.patch.object(chat.usage_service, "assert_quota"), \
             mock.patch.object(chat.orchestrator, "dispatch_stream", side_effect=stream):
            response = chat.chat_stream(ChatRequest(message="test"), self.user, self.db)
            self.assert_released()
            async def collect():
                return [part async for part in response.body_iterator]
            parts = asyncio.run(collect())
        self.assertIn("[DONE]", "".join(parts))
        self.assertIsNone(get_usage_scope())

    def test_stream_helper_prepares_eagerly(self):
        def stream(*args):
            self.assert_released()
            yield "answer"
        with mock.patch.object(router_service, "prepare_context", side_effect=self.context), \
             mock.patch.object(router_service.orchestrator, "dispatch_stream", side_effect=stream):
            result = router_service.route_chat_stream("通用", None, "test", [], self.db, self.USER)
            self.assert_released()
            self.assertEqual(list(result), ["answer"])

    def test_plan_reopens_only_to_persist_result(self):
        def model(**kwargs):
            self.assert_released()
            self.assertIsInstance(kwargs["user_profile"], dict)
            return {"profile_update": {"target_exam": "国考"}}
        with mock.patch("app.services.plan_service.call_llm_for_plan_review", side_effect=model):
            result = plan_service.generate_plan(self.db, self.USER, "test")
        self.assertEqual(result["profile_update"]["target_exam"], "国考")
        self.assertEqual(self.db.query(UserProfile).filter_by(user_id=self.USER).one().target_exam, "国考")

    def test_review_reopens_only_to_persist_result(self):
        def model(**kwargs):
            self.assert_released()
            return {"wrong_question_review": {"items": [{"knowledge_point": "test"}]}}
        with mock.patch("app.services.review_service.call_llm_for_plan_review", side_effect=model):
            review_service.analyze(self.db, self.USER, "test")
        self.assertEqual(self.db.query(WrongQuestion).filter_by(user_id=self.USER).count(), 1)

    def test_exam_coach_releases_context_and_keeps_owner(self):
        from app.agents.exam_coach_agent import exam_coach_agent
        def context(db, user_id, *args):
            self.assertEqual(user_id, self.USER)
            db.query(User).filter_by(id=user_id).one()
            return {"task": {"id": 1}}
        def model(*args):
            self.assert_released()
            return "answer"
        with mock.patch.object(exam.service, "get_task"), \
             mock.patch.object(exam.service, "coach_context", side_effect=context), \
             mock.patch("app.services.usage_service.usage_service.assert_quota"), \
             mock.patch.object(exam_coach_agent, "run", side_effect=model):
            result = exam.coach(1, CoachInput(question_id="q", message="test"), self.user, self.db)
        self.assertEqual(result["reply"], "answer")

    def test_database_failure_never_dispatches_model_and_returns_safe_error(self):
        error = OperationalError("test", {"private": "must-not-appear"}, Exception("test"))
        with mock.patch("app.services.ai_learning_service.ai_learning_service.build_knowledge_block", side_effect=error), \
             mock.patch.object(router_service.orchestrator, "dispatch") as model:
            with self.assertRaises(HTTPException) as result:
                asyncio.run(chat.chat(ChatRequest(message="test", module="大模型学习"), self.user, self.db))
            self.assertEqual(result.exception.status_code, 503)
            self.assertNotIn("must-not-appear", result.exception.detail)
            model.assert_not_called()
        for module, method, payload, path in [
            (plan, plan.generate_plan, PlanGenerateRequest(user_request="test"), "app.services.plan_service.plan_service.generate_plan"),
            (review, review.analyze_question, ReviewAnalyzeRequest(question="test"), "app.services.review_service.review_service.analyze"),
        ]:
            with mock.patch(path, side_effect=error):
                with self.assertRaises(HTTPException) as result:
                    asyncio.run(method(payload, self.db.get(User, self.USER), self.db))
                self.assertEqual(result.exception.status_code, 503)

    def test_accounting_failure_is_explicit_and_does_not_repeat_model(self):
        with mock.patch.object(router_service, "prepare_context", side_effect=self.context), \
             mock.patch.object(router_service.orchestrator, "dispatch", side_effect=UsageAccountingError()) as model:
            with self.assertRaises(HTTPException) as result:
                asyncio.run(chat.chat(ChatRequest(message="test"), self.user, self.db))
            self.assertEqual(result.exception.status_code, 503)
            self.assertIn("记账失败", result.exception.detail)
            self.assertEqual(model.call_count, 1)
        for method, payload, path in [
            (plan.generate_plan, PlanGenerateRequest(user_request="test"), "app.services.plan_service.plan_service.generate_plan"),
            (review.analyze_question, ReviewAnalyzeRequest(question="test"), "app.services.review_service.review_service.analyze"),
        ]:
            with mock.patch(path, side_effect=UsageAccountingError()) as model:
                with self.assertRaises(HTTPException) as result:
                    asyncio.run(method(payload, self.db.get(User, self.USER), self.db))
                self.assertEqual(result.exception.status_code, 503)
                self.assertEqual(model.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
