"""Real, isolated PostgreSQL concurrency; all model traffic is mocked."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
from threading import Barrier, Event, Lock
from types import SimpleNamespace
import unittest
from unittest import mock
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["APP_ENV"] = "development"
os.environ["AUTH_SECRET_KEY"] = "concurrency-test"
os.environ["LLM_API_KEY"] = "not-called"

from sqlalchemy import create_engine, func, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.exc import IntegrityError
import app.models
from app.models.user import User
from app.models.llm_usage_event import LlmUsageEvent
from app.models.ai_learning import AiLearningChunk, AiLearningProgress, AiLearningReview
from app.models.ai_learning_generated_day import AiLearningGeneratedDay
from app.models.custom_course import CustomCourse, CustomCourseLesson, CustomCourseProgress
from app.models.custom_course_recall import CustomCourseRecall
from app.repositories.ai_learning_repository import AiLearningRepository
from app.services.ai_learning_service import ai_learning_service, GenerationError
from app.services.custom_course_service import custom_course_service
from app.services.generation_concurrency import start_batch, claim_executor, lock_result
from app.services.generation_review_service import generation_review_service, ReviewContentChangedError
from app.services.usage_service import usage_service, current_usage_month
from app.core.usage_context import UsageAccountingError, usage_scope
from app.services.llm_service import LLMService, REQUEST_TIMEOUT
from app.services.custom_course_constants import GENERATING_TIMEOUT_SECONDS
from tests.postgresql_fixture import temporary_postgresql, upgrade
from tests.test_generated_day_validate import good
from tests.test_custom_course_validate import make_outline


def lesson():
    payload = {"lesson_markdown": "## 今日目标\n内容\n## 动手练习\n练习",
            "knowledge_points": ["知识"], "quiz_spares": [],
            "quiz": [{"question": f"题{i}", "options": [{"key": k, "text": k} for k in "ABCD"],
                      "answer": "A", "explanation": "解析"} for i in range(3)]}
    payload["quiz_spares"] = [{**q, "question": "备用" + q["question"]} for q in payload["quiz"]]
    return payload


class PostgreSQLConcurrency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = temporary_postgresql()
        bootstrap = cls.fixture.__enter__()
        cls.addClassCleanup(cls.fixture.__exit__, None, None, None)
        upgrade(bootstrap)
        cls.engine = create_engine(bootstrap.url, pool_size=5, max_overflow=5,
            pool_timeout=10, connect_args={"options": "-c timezone=UTC", "connect_timeout": 10})
        cls.addClassCleanup(cls.engine.dispose)
        cls.sessions = sessionmaker(cls.engine, autoflush=False)

    def setUp(self):
        self.uid = "u-" + uuid4().hex
        with self.sessions() as db:
            db.add(User(id=self.uid, password_hash="not-a-real-hash", token_usage_month="2020-01", token_used_month=99))
            db.commit()
        self.patch_usage = mock.patch("app.services.usage_service.SessionLocal", self.sessions)
        self.patch_usage.start()
        self.addCleanup(self.patch_usage.stop)

    def parallel(self, function, count=4):
        barrier = Barrier(count)
        def worker(index):
            with self.sessions() as db:
                barrier.wait(timeout=10)
                return function(db, index)
        with ThreadPoolExecutor(max_workers=count) as pool:
            futures = [pool.submit(worker, i) for i in range(count)]
            return [f.result(timeout=30) for f in futures]

    def course(self, status="active"):
        with self.sessions() as db:
            row = CustomCourse(user_id=self.uid, status=status, topic="主题", outline=make_outline())
            db.add(row)
            db.commit()
            return row.id

    def generated(self, status="generating", day=5):
        with self.sessions() as db:
            row = AiLearningGeneratedDay(user_id=self.uid, day=day, status=status,
                generation_version=1, generating_started_at=datetime.utcnow())
            db.add(row)
            db.commit()
            return row.id

    def test_usage_month_rollover_snapshot_assert_and_record(self):
        # snapshots have preloaded stale User identities before concurrent record.
        def work(db, i):
            stale = db.get(User, self.uid)
            if i % 3 == 0:
                return usage_service.snapshot(db, stale)
            if i % 3 == 1:
                usage_service.assert_quota(self.uid)
            usage_service.record(self.uid, "test", "mock", 3, 7, 10, call_id=str(uuid4()))
        self.parallel(work, 9)
        with self.sessions() as db:
            user = db.get(User, self.uid)
            total = db.query(func.sum(LlmUsageEvent.total_tokens)).filter_by(user_id=self.uid).scalar()
            self.assertEqual(user.token_usage_month, current_usage_month())
            self.assertEqual(user.token_used_month, total)
            self.assertEqual(total, 60)

    def test_usage_duplicate_call_and_historical_null(self):
        call_id = str(uuid4())
        self.parallel(lambda db, i: usage_service.record(self.uid, "test", "mock", 1, 2, 3, call_id=call_id))
        self.parallel(lambda db, i: usage_service.record(self.uid, "test", "mock", 1, 2, 3), 3)
        with self.sessions() as db:
            self.assertEqual(db.get(User, self.uid).token_used_month, 12)
            self.assertEqual(db.query(LlmUsageEvent).filter_by(user_id=self.uid).count(), 4)

    def test_usage_failure_is_safe_rolls_back_and_returns_connection(self):
        with mock.patch("sqlalchemy.orm.Session.commit", side_effect=RuntimeError("private SQL parameters")):
            with self.assertRaises(UsageAccountingError) as caught:
                usage_service.record(self.uid, "test", "mock", 1, 2, 3)
        self.assertNotIn("private", str(caught.exception))
        self.assertEqual(self.engine.pool.checkedout(), 0)
        with self.sessions() as db:
            self.assertEqual(db.get(User, self.uid).token_used_month, 99)
            self.assertEqual(db.query(LlmUsageEvent).filter_by(user_id=self.uid).count(), 0)

    def test_missing_usage_subject_and_utc_month_boundary(self):
        with self.assertRaises(UsageAccountingError):
            usage_service.assert_quota("absent-" + uuid4().hex)
        self.assertEqual(current_usage_month(datetime(2026, 9, 30, 15, 59)), "2026-09")
        self.assertEqual(current_usage_month(datetime(2026, 9, 30, 16, 0)), "2026-10")

    def test_sdk_call_ids_are_unique_and_duplicate_stream_tail_is_one_event(self):
        service = LLMService(api_key="mock", base_url="https://mock.invalid/v1", model_name="mock")
        self.addCleanup(service._client.close)
        usage = SimpleNamespace(prompt_tokens=3, completion_tokens=7, total_tokens=10)
        response = SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))])
        chunk = SimpleNamespace(usage=usage, choices=[])
        with mock.patch.object(service._client.chat.completions, "create", return_value=iter([chunk, chunk])):
            with usage_scope(self.uid, "ask"):
                list(service.chat_completion_stream([]))
        with mock.patch.object(service._client.chat.completions, "create", return_value=response):
            with usage_scope(self.uid, "grade"):
                service.chat_completion([])
                service.chat_completion([])
        with self.sessions() as db:
            rows = db.query(LlmUsageEvent).filter_by(user_id=self.uid).all()
            self.assertEqual(len(rows), 3)
            self.assertEqual(len({row.call_id for row in rows}), 3)
            self.assertEqual(db.get(User, self.uid).token_used_month, 30)

    def test_unique_new_placeholder(self):
        def create(db, i):
            try:
                AiLearningRepository(db).create_generated_day(self.uid, 5)
                return True
            except IntegrityError:
                db.rollback()
                return False
        self.assertEqual(sum(self.parallel(create)), 1)

    def test_failed_and_stale_restart_cas_single_winner(self):
        for status in ("failed", "generating"):
            row_id = self.generated(status, day=5 if status == "failed" else 6)
            barrier = Barrier(4)
            def restart(db, i):
                row = db.get(AiLearningGeneratedDay, row_id)
                barrier.wait(timeout=10)
                version = start_batch(db, row, {"status": "generating", "generating_started_at": datetime.utcnow()})
                db.commit()
                return version
            self.assertEqual(sum(v is not None for v in self.parallel(restart)), 1)

    def assert_service_restart_single_winner(self, initial_status):
        row_id = self.generated(initial_status)
        with self.sessions() as db:
            row = db.get(AiLearningGeneratedDay, row_id)
            row.generating_started_at = datetime.utcnow() - timedelta(seconds=301)
            if initial_status == "generating":
                row.execution_token = "old-executor"
            db.commit()
        observed = Barrier(2)
        def preflight():
            observed.wait(timeout=10)
        with mock.patch.object(ai_learning_service, "derive_unlock", return_value=(5, 5)), \
             mock.patch.object(usage_service, "assert_current_quota", side_effect=preflight):
            outcomes = self.parallel(lambda db, i: ai_learning_service.generate_day_content(db, self.uid, 5, run_llm=False), count=2)
        winners = [result for result in outcomes if result.get("accepted")]
        self.assertEqual(len(winners), 1, outcomes)
        self.assertEqual(winners[0]["generation_version"], 2)
        with self.sessions() as db:
            self.assertEqual(db.get(AiLearningGeneratedDay, row_id).generation_version, 2)
        # The captured job version is the exact accepted batch; duplicate jobs pay once.
        with mock.patch.object(ai_learning_service, "_render_day_prompt", return_value="json"), \
             mock.patch("app.services.ai_learning_service.complete_json", return_value=good(5)) as paid:
            self.parallel(lambda db, i: ai_learning_service.continue_day_generation(db, self.uid, 5, winners[0]["generation_version"]), count=2)
            self.assertEqual(paid.call_count, 1)
        with self.sessions() as db:
            self.assertEqual(db.get(AiLearningGeneratedDay, row_id).generation_version, 2)

    def test_service_failed_restart_preflight_only_one_winner(self):
        self.assert_service_restart_single_winner("failed")

    def test_service_timeout_takeover_preflight_only_one_winner(self):
        self.assert_service_restart_single_winner("generating")

    def test_service_revision_preflight_only_one_winner_and_one_model(self):
        row_id = self.generated("pending_review")
        with self.sessions() as db:
            row = db.get(AiLearningGeneratedDay, row_id)
            row.ai_review = {"issues": [{"target": "题目", "problem": "错误", "suggestion": "调整"}]}
            row.content_json = {"old": "draft"}
            db.commit()
        observed = Barrier(2)
        def preflight():
            observed.wait(timeout=10)
        def revise(db, index):
            try:
                return ai_learning_service.revise_day_content(db, self.uid, 5)
            except GenerationError as error:
                self.assertEqual(error.status_code, 409)
                return {"conflict": True}
        with mock.patch.object(ai_learning_service, "derive_unlock", return_value=(5, 5)), \
             mock.patch.object(usage_service, "assert_current_quota", side_effect=preflight), \
             mock.patch.object(ai_learning_service, "_render_day_prompt", return_value="json"), \
             mock.patch("app.services.ai_learning_service.complete_json", return_value=good(5)) as paid:
            outcomes = self.parallel(revise, count=2)
            self.assertEqual(paid.call_count, 1)
            self.assertEqual(sum(bool(result.get("conflict")) for result in outcomes), 1)
        with self.sessions() as db:
            self.assertEqual(db.get(AiLearningGeneratedDay, row_id).generation_version, 2)

    def test_old_executor_cannot_write_new_batch(self):
        row_id = self.generated()
        with self.sessions() as db:
            row = db.get(AiLearningGeneratedDay, row_id)
            token = claim_executor(db, row, 1)
        with self.sessions() as db:
            row = db.get(AiLearningGeneratedDay, row_id)
            self.assertEqual(start_batch(db, row, {"status": "generating"}), 2)
            db.commit()
        with self.sessions() as db:
            self.assertIsNone(lock_result(db, AiLearningGeneratedDay, row_id, self.uid, 1, token))

    def test_stale_background_version_never_claims_or_pays_for_new_batch(self):
        row_id = self.generated()
        with self.sessions() as db:
            row = db.get(AiLearningGeneratedDay, row_id)
            start_batch(db, row, {"status": "generating"})
            db.commit()
        with mock.patch("app.services.ai_learning_service.complete_json") as model:
            with self.sessions() as db:
                ai_learning_service.continue_day_generation(db, self.uid, 5, 1)
            model.assert_not_called()
        with self.sessions() as db:
            self.assertIsNone(db.get(AiLearningGeneratedDay, row_id).execution_token)

    def assert_model_has_no_transaction(self):
        self.assertEqual(self.engine.pool.checkedout(), 0)
        with self.engine.connect() as connection:
            count = connection.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND state='idle in transaction'")).scalar_one()
            self.assertEqual(count, 0)

    def test_duplicate_day_background_only_one_model_call_and_short_wait(self):
        self.generated()
        entered, finish = Event(), Event()
        calls = []
        def model(*a, **k):
            self.assert_model_has_no_transaction()
            calls.append(1)
            entered.set()
            self.assertTrue(finish.wait(10))
            return good(5)
        def run():
            with self.sessions() as db:
                return ai_learning_service.continue_day_generation(db, self.uid, 5, 1)
        with mock.patch.object(ai_learning_service, "_render_day_prompt", return_value="json"), mock.patch("app.services.ai_learning_service.complete_json", side_effect=model):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(run)
                self.assertTrue(entered.wait(10))
                second = pool.submit(run)
                self.assertEqual(second.result(10), "generating")
                finish.set()
                self.assertEqual(first.result(10), "pending_review")
        self.assertEqual(len(calls), 1)

    def test_custom_duplicate_outline_and_lesson_background(self):
        course_id = self.course("generating")
        with mock.patch.object(custom_course_service, "_generate_outline", return_value=(make_outline(), make_outline())) as model:
            outcomes = self.parallel(lambda db, i: self.capture_conflict(lambda: custom_course_service.fill_outline(db, self.uid, course_id, version=0)))
            self.assertEqual(model.call_count, 1)
            self.assertEqual(outcomes.count("ok"), 1)
        with self.sessions() as db:
            custom_course_service.confirm(db, self.uid, course_id)
            view = custom_course_service.start_lesson_generation(db, self.uid, course_id, 1)
        with mock.patch("app.services.custom_course_llm.complete_json", return_value=lesson()) as model:
            self.parallel(lambda db, i: self.capture_conflict(lambda: custom_course_service.complete_claimed_lesson(db, self.uid, course_id, 1, view["generation_version"])))
            self.assertEqual(model.call_count, 1)

    @staticmethod
    def capture_conflict(function):
        from app.services.custom_course_errors import CustomCourseError
        try:
            function()
            return "ok"
        except CustomCourseError as exc:
            if exc.status_code != 409:
                raise
            return "conflict"

    def test_approve_failure_whole_transaction_rolls_back_and_stable_fk(self):
        from app.services.ai_learning_generation_validate import normalize_generated_day
        content = normalize_generated_day(good(), 5)
        self.generated("pending_review")
        with self.sessions() as db:
            row = AiLearningRepository(db).get_generated_day(self.uid, 5)
            row.content_json, row.quiz = content["content_json"], content["quiz"]
            db.commit()
            with mock.patch.object(ai_learning_service, "_schedule_reviews_for_generated", side_effect=RuntimeError("fail")):
                with self.assertRaises(RuntimeError):
                    ai_learning_service.approve_generated_day(db, self.uid, 5)
        with self.sessions() as db:
            self.assertEqual(AiLearningRepository(db).get_generated_day(self.uid, 5).status, "pending_review")
            self.assertEqual(db.query(AiLearningChunk).filter_by(owner_user_id=self.uid).count(), 0)
            ai_learning_service.approve_generated_day(db, self.uid, 5)
            card = db.query(AiLearningChunk).filter_by(owner_user_id=self.uid, section_type="knowledge").first()
            card_id = card.id
            repo = AiLearningRepository(db)
            repo.restart_generated(self.uid, 5)
            repo.delete_generated_chunks(self.uid, 5)
            self.assertIsNotNone(db.get(AiLearningChunk, card_id))
            repo.save_generated_content(self.uid, 5, content["content_json"], content["quiz"], "")
            ai_learning_service.approve_generated_day(db, self.uid, 5)
            self.assertEqual(db.get(AiLearningChunk, card_id).id, card_id)

    def test_confirm_row_lock_prevents_concurrent_outline_regeneration(self):
        from app.services.custom_course_errors import CustomCourseError
        from app.services.custom_course_validate import normalize_outline
        course_id = self.course("draft")
        validating, release_confirm, updating = Event(), Event(), Event()
        def validate(*args, **kwargs):
            validating.set()
            self.assertTrue(release_confirm.wait(10))
            return normalize_outline(*args, **kwargs)
        def cas(*args, **kwargs):
            updating.set()
            return start_batch(*args, **kwargs)
        def confirm():
            with self.sessions() as db:
                custom_course_service.confirm(db, self.uid, course_id)
        def regenerate():
            with self.sessions() as db:
                try:
                    accepted = custom_course_service.begin_regenerate_outline(db, self.uid, course_id)
                    custom_course_service.fill_outline(db, self.uid, course_id, version=accepted.generation_version)
                except CustomCourseError as error:
                    self.assertEqual(error.status_code, 409)
                    return "conflict"
                return "unexpected"
        with mock.patch("app.services.custom_course_service.normalize_outline", side_effect=validate), \
             mock.patch("app.services.custom_course_service.start_batch", side_effect=cas), \
             mock.patch.object(custom_course_service, "_generate_outline", return_value=(make_outline(), make_outline())) as paid:
            with ThreadPoolExecutor(max_workers=2) as pool:
                accepted = pool.submit(confirm)
                self.assertTrue(validating.wait(10))
                rejected = pool.submit(regenerate)
                self.assertTrue(updating.wait(10))
                self.assertFalse(rejected.done())
                release_confirm.set()
                accepted.result(10)
                self.assertEqual(rejected.result(10), "conflict")
            paid.assert_not_called()
        with self.sessions() as db:
            row = db.get(CustomCourse, course_id)
            self.assertEqual((row.status, row.generation_version, row.execution_token), ("active", 0, None))

    def test_outline_regeneration_claim_prevents_confirm_until_completion(self):
        from app.services.custom_course_errors import CustomCourseError
        course_id = self.course("draft")
        modeling, finish = Event(), Event()
        def model(*args, **kwargs):
            modeling.set()
            self.assertTrue(finish.wait(10))
            return make_outline(), make_outline()
        def regenerate():
            with self.sessions() as db:
                accepted = custom_course_service.begin_regenerate_outline(db, self.uid, course_id)
                return custom_course_service.fill_outline(db, self.uid, course_id, version=accepted.generation_version).status
        with self.sessions() as confirming:
            self.assertEqual(confirming.get(CustomCourse, course_id).status, "draft")
            with mock.patch.object(custom_course_service, "_generate_outline", side_effect=model) as paid:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    generating = pool.submit(regenerate)
                    self.assertTrue(modeling.wait(10))
                    try:
                        with self.assertRaises(CustomCourseError) as raised:
                            custom_course_service.confirm(confirming, self.uid, course_id)
                        self.assertEqual((raised.exception.status_code, raised.exception.code), (409, "generating"))
                    finally:
                        finish.set()
                    self.assertEqual(generating.result(10), "draft")
                self.assertEqual(paid.call_count, 1)
            row = confirming.get(CustomCourse, course_id)
            self.assertEqual((row.status, row.generation_version, row.execution_token), ("draft", 1, None))
            custom_course_service.confirm(confirming, self.uid, course_id)
        with self.sessions() as db:
            row = db.get(CustomCourse, course_id)
            self.assertEqual((row.status, row.generation_version, row.execution_token), ("active", 1, None))

    def test_confirm_quiz_and_recall_concurrent_idempotency(self):
        course_id = self.course("draft")
        self.parallel(lambda db, i: custom_course_service.confirm(db, self.uid, course_id))
        with self.sessions() as db:
            db.add(CustomCourseLesson(course_id=course_id, user_id=self.uid, day=1, status="ready", **lesson()))
            db.commit()
        answers = [{"question_index": i, "answer": "A"} for i in range(1, 4)]
        self.parallel(lambda db, i: custom_course_service.submit_quiz(db, self.uid, course_id, 1, answers))
        with self.sessions() as db:
            self.assertEqual(db.query(CustomCourseProgress).filter_by(course_id=course_id).count(), 1)
            self.assertEqual(db.query(CustomCourseRecall).filter_by(course_id=course_id).count(), 3)
            recall = db.query(CustomCourseRecall).filter_by(course_id=course_id).first()
            recall_id = recall.id
            recall.due_date = "2000-01-01"
            db.commit()
        self.parallel(lambda db, i: custom_course_service.complete_recall(db, self.uid, course_id, recall_id, True))
        with self.sessions() as db:
            self.assertEqual(db.get(CustomCourseRecall, recall_id).interval_days, 15)

    def prepare_public_quiz(self):
        from app.services.ai_learning_generation_validate import normalize_generated_day
        payload = normalize_generated_day(good(), 5)
        self.generated("pending_review")
        with self.sessions() as db:
            for day in range(1, 5):
                db.add(AiLearningProgress(user_id=self.uid, day=day, quiz_taken=True, quiz_score=3, quiz_total=3))
            row = AiLearningRepository(db).get_generated_day(self.uid, 5)
            row.content_json, row.quiz = payload["content_json"], payload["quiz"]
            db.commit()
            ai_learning_service.approve_generated_day(db, self.uid, 5)

    def test_exam_submission_concurrent_is_one_attempt_and_one_review(self):
        import json
        from app.models.exam_learning import ExamTask, ExamAttempt
        from app.services.exam_content import CONTENT_DIR
        from app.services.exam_learning_service import ExamLearningService
        package = json.loads((CONTENT_DIR / "content.json").read_text(encoding="utf-8"))
        package["lessons"] = {row["skill_id"]: row for row in package["lessons"]}
        package["version"] = "synthetic-concurrency-test"
        service = ExamLearningService(SimpleNamespace(load=lambda: package))
        q = next(row for row in package["questions"] if row["purpose"] == "practice")
        with self.sessions() as db:
            task = ExamTask(user_id=self.uid, task_key="concurrent-submit", kind="practice", title="交卷",
                skill_id=q["skill_id"], scheduled_date="2026-10-11", estimated_minutes=10, reason="测试",
                status="in_progress", content={"questions": [q], "skill_title": "技能"})
            db.add(task)
            db.commit()
            task_id = task.id
        body = {"question_id": q["id"], "submission_id": "same-submission", "answer": q["answer"],
                "skipped": False, "reasoning": "方法", "confidence": None, "elapsed_seconds": 1,
                "timing_valid": True, "error_reason": "待确认"}
        results = self.parallel(lambda db, i: service.submit(db, self.uid, task_id, body))
        self.assertTrue(all(row["feedback"]["persisted"] for row in results))
        with self.sessions() as db:
            self.assertEqual(db.query(ExamAttempt).filter_by(user_id=self.uid).count(), 1)
            self.assertEqual(db.query(ExamTask).filter_by(user_id=self.uid, kind="review").count(), 1)
            self.assertEqual(db.get(ExamTask, task_id).status, "completed")

    def test_public_quiz_and_review_concurrent_only_one_interval_advance(self):
        self.prepare_public_quiz()
        answers = [{"question_index": i, "answer": "B"} for i in range(1, 4)]
        self.parallel(lambda db, i: ai_learning_service.grade_quiz(db, 5, answers, self.uid))
        with self.sessions() as db:
            reviews = db.query(AiLearningReview).filter_by(user_id=self.uid).all()
            self.assertTrue(reviews)
            knowledge_reviews = [row for row in reviews if db.get(AiLearningChunk, row.chunk_id).section_type == "knowledge"]
            self.assertTrue(all(row.interval_days == 2 for row in knowledge_reviews))
            row = knowledge_reviews[0]
            card_id = row.chunk_id
            row.due_date = "2000-01-01"
            db.commit()
        self.parallel(lambda db, i: AiLearningRepository(db).complete_review(card_id, user_id=self.uid))
        with self.sessions() as db:
            row = AiLearningRepository(db).get_review(card_id, self.uid)
            self.assertEqual(row.interval_days, 4)
            self.assertEqual(row.review_count, 1)

    def prepare_due_quiz_review(self):
        self.prepare_public_quiz()
        with self.sessions() as db:
            card = db.query(AiLearningChunk).filter_by(owner_user_id=self.uid, day=5, section_type="knowledge").first()
            row = AiLearningRepository(db).get_review(card.id, self.uid)
            row.due_date = "2000-01-01"
            row.interval_days = 1
            row.review_count = 0
            row.last_reviewed_at = None
            db.commit()
            return card.id

    def test_quiz_first_blocks_review_and_fresh_due_date_prevents_extra_advance(self):
        card_id = self.prepare_due_quiz_review()
        grading, finish_grade, reviewing = Event(), Event(), Event()
        original = ai_learning_service._reschedule_after_quiz
        def reschedule(*args, **kwargs):
            grading.set()
            self.assertTrue(finish_grade.wait(10))
            return original(*args, **kwargs)
        answers = [{"question_index": i, "answer": "B"} for i in range(1, 4)]
        def quiz():
            with self.sessions() as db:
                return ai_learning_service.grade_quiz(db, 5, answers, self.uid)
        def review():
            with self.sessions() as db:
                reviewing.set()
                try:
                    ai_learning_service.complete_review(db, card_id, self.uid)
                except ValueError as error:
                    self.assertIn("尚未到期", str(error))
                    return "not_due"
                return "unexpected"
        with mock.patch.object(ai_learning_service, "_reschedule_after_quiz", side_effect=reschedule):
            with ThreadPoolExecutor(max_workers=2) as pool:
                passing = pool.submit(quiz)
                self.assertTrue(grading.wait(10))
                delayed = pool.submit(review)
                self.assertTrue(reviewing.wait(10))
                self.assertFalse(delayed.done())
                finish_grade.set()
                self.assertEqual(passing.result(10)["score"], 3)
                self.assertEqual(delayed.result(10), "not_due")
        with self.sessions() as db:
            row = AiLearningRepository(db).get_review(card_id, self.uid)
            self.assertEqual((row.interval_days, row.review_count), (2, 0))

    def test_review_first_quiz_fresh_interval_advances_twice_without_lost_update(self):
        card_id = self.prepare_due_quiz_review()
        reviewed, finish_review, grading = Event(), Event(), Event()
        original = AiLearningRepository.complete_review
        def complete(repo, *args, **kwargs):
            result = original(repo, *args, **kwargs)
            reviewed.set()
            self.assertTrue(finish_review.wait(10))
            return result
        answers = [{"question_index": i, "answer": "B"} for i in range(1, 4)]
        def review():
            with self.sessions() as db:
                return ai_learning_service.complete_review(db, card_id, self.uid)
        def quiz():
            with self.sessions() as db:
                grading.set()
                return ai_learning_service.grade_quiz(db, 5, answers, self.uid)
        with mock.patch.object(AiLearningRepository, "complete_review", new=complete):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(review)
                self.assertTrue(reviewed.wait(10))
                second = pool.submit(quiz)
                self.assertTrue(grading.wait(10))
                self.assertFalse(second.done())
                finish_review.set()
                self.assertEqual(first.result(10)["interval_days"], 2)
                self.assertEqual(second.result(10)["score"], 3)
        with self.sessions() as db:
            row = AiLearningRepository(db).get_review(card_id, self.uid)
            self.assertEqual((row.interval_days, row.review_count), (4, 1))
            self.assertIsNotNone(row.last_reviewed_at)

    def test_subjective_grade_releases_model_connection(self):
        self.prepare_public_quiz()
        with self.sessions() as db:
            cards = db.query(AiLearningChunk).filter_by(owner_user_id=self.uid, section_type="question").all()
            for card in cards:
                card.options = []
            db.commit()
        def model(*a, **k):
            self.assert_model_has_no_transaction()
            return {"items": [{"question_index": i, "judgement": "正确", "basis": "原文",
                               "reason_type": "无", "correct_conclusion": "结论"} for i in range(1, 4)]}
        with mock.patch("app.services.ai_learning_service.complete_json", side_effect=model):
            with self.sessions() as db:
                result = ai_learning_service.grade_quiz(db, 5, [{"question_index": i, "answer": "作答"} for i in range(1, 4)], self.uid)
                self.assertEqual(result["score"], 3)

    def test_subjective_grade_rejects_questions_changed_during_model(self):
        self.prepare_public_quiz()
        with self.sessions() as db:
            for card in db.query(AiLearningChunk).filter_by(owner_user_id=self.uid, section_type="question"):
                card.options = []
            db.commit()
        def model(*a, **k):
            self.assert_model_has_no_transaction()
            with self.sessions() as concurrent:
                card = concurrent.query(AiLearningChunk).filter_by(owner_user_id=self.uid, section_type="question").first()
                card.content = "新版题目"
                concurrent.commit()
            return {"items": [{"question_index": i, "judgement": "正确", "basis": "原文", "reason_type": "无", "correct_conclusion": "结论"} for i in range(1, 4)]}
        with mock.patch("app.services.ai_learning_service.complete_json", side_effect=model) as paid:
            with self.sessions() as db:
                with self.assertRaises(GenerationError) as raised:
                    ai_learning_service.grade_quiz(db, 5, [{"question_index": i, "answer": "作答"} for i in range(1, 4)], self.uid)
                self.assertEqual((raised.exception.status_code, raised.exception.code), (409, "quiz_changed"))
            self.assertEqual(paid.call_count, 1)
        with self.sessions() as db:
            self.assertIsNone(AiLearningRepository(db).get_progress(5, self.uid))

    def test_http_background_tasks_release_original_authenticated_request(self):
        from fastapi.testclient import TestClient
        from app.main import create_app
        from app.core.database import get_db
        from app.services.security import issue_token
        app = create_app()
        request_sessions = []
        def request_db():
            with self.sessions() as db:
                request_sessions.append(db)
                yield db
        app.dependency_overrides[get_db] = request_db
        client = TestClient(app)
        self.addCleanup(client.close)
        headers = {"Authorization": "Bearer " + issue_token(self.uid)}
        def model(*args, **kwargs):
            self.assert_model_has_no_transaction()
            self.assertTrue(request_sessions)
            self.assertTrue(all(not db.in_transaction() for db in request_sessions))
            return lesson()
        def outline(*args, **kwargs):
            model()
            return make_outline(), make_outline()
        with mock.patch("app.core.database.SessionLocal", self.sessions), \
             mock.patch.object(custom_course_service, "_generate_outline", side_effect=outline), \
             mock.patch("app.services.custom_course_llm.complete_json", side_effect=model):
            response = client.post("/api/custom-courses", json={"topic": "测试"}, headers=headers)
            self.assertEqual(response.status_code, 201, response.text)
            course_id = response.json()["id"]
            response = client.post(f"/api/custom-courses/{course_id}/regenerate-outline", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            response = client.post(f"/api/custom-courses/{course_id}/confirm", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            with self.sessions() as db:
                row = db.query(CustomCourseLesson).filter_by(course_id=course_id, day=1).one()
                row.status = "failed"
                db.commit()
            response = client.post(f"/api/custom-courses/{course_id}/lessons/1/generate", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            answers = [{"question_index": i, "answer": "A"} for i in range(1, 4)]
            response = client.post(f"/api/custom-courses/{course_id}/quiz/1/submit", json={"answers": answers}, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
        self.assert_model_has_no_transaction()

    def test_platform_http_generate_and_pass_background_release_request(self):
        from fastapi.testclient import TestClient
        from app.main import create_app
        from app.core.database import get_db
        from app.services.security import issue_token
        app = create_app()
        requests = []
        def request_db():
            with self.sessions() as db:
                requests.append(db)
                yield db
        app.dependency_overrides[get_db] = request_db
        client = TestClient(app)
        self.addCleanup(client.close)
        headers = {"Authorization": "Bearer " + issue_token(self.uid)}
        def model(day):
            def generate(*args, **kwargs):
                self.assert_model_has_no_transaction()
                self.assertTrue(all(not db.in_transaction() for db in requests))
                return good(day)
            return generate
        with mock.patch("app.core.database.SessionLocal", self.sessions), \
             mock.patch.object(ai_learning_service, "ensure_user_seeded"), \
             mock.patch.object(ai_learning_service, "_render_day_prompt", return_value="json"), \
             mock.patch.object(ai_learning_service, "derive_unlock", return_value=(5, 5)), \
             mock.patch("app.services.ai_learning_service.complete_json", side_effect=model(5)):
            response = client.post("/api/ai-learning/day-content/5/generate", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
        with self.sessions() as db:
            ai_learning_service.approve_generated_day(db, self.uid, 5)
        answers = [{"question_index": i, "answer": "B"} for i in range(1, 4)]
        with mock.patch("app.core.database.SessionLocal", self.sessions), \
             mock.patch.object(ai_learning_service, "ensure_user_seeded"), \
             mock.patch.object(ai_learning_service, "_render_day_prompt", return_value="json"), \
             mock.patch.object(ai_learning_service, "derive_unlock", return_value=(6, 6)), \
             mock.patch("app.services.ai_learning_service.complete_json", side_effect=model(6)) as paid:
            response = client.post("/api/ai-learning/quiz/submit", json={"day": 5, "answers": answers}, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(paid.call_count, 1)

    def test_quota_exhausted_background_only_fails_its_unclaimed_version(self):
        from app.services.pre_generation import complete_lesson_job, continue_day_generation_job
        from app.core.usage_context import QuotaExceededError
        course_id = self.course()
        day_id = self.generated()
        with self.sessions() as db:
            view = custom_course_service.start_lesson_generation(db, self.uid, course_id, 1)
        with mock.patch("app.core.database.SessionLocal", self.sessions), \
             mock.patch.object(usage_service, "assert_quota", side_effect=QuotaExceededError(used=1, quota=1, next_month="2026-11")):
            complete_lesson_job(self.uid, course_id, 1, view["generation_version"] - 1)
            with self.sessions() as db:
                self.assertEqual(db.query(CustomCourseLesson).filter_by(course_id=course_id).one().status, "generating")
            complete_lesson_job(self.uid, course_id, 1, view["generation_version"])
            continue_day_generation_job(self.uid, 5, 1)
        with self.sessions() as db:
            self.assertEqual(db.query(CustomCourseLesson).filter_by(course_id=course_id).one().status, "failed")
            self.assertEqual(db.get(AiLearningGeneratedDay, day_id).status, "failed")

    def test_three_reviews_release_connection_and_reject_changed_batch(self):
        course_id = self.course("draft")
        with self.sessions() as db:
            row = CustomCourseLesson(course_id=course_id, user_id=self.uid, day=1, status="ready", **lesson())
            db.add(row)
            db.commit()
            lesson_id = row.id
        day_id = self.generated("pending_review")
        review = {"verdict": "pass", "score": 100, "summary": "可用", "issues": []}
        cases = [(CustomCourse, course_id, lambda db: generation_review_service.review_outline(db, self.uid, course_id), "outline_ai_review"),
                 (CustomCourseLesson, lesson_id, lambda db: generation_review_service.review_lesson(db, self.uid, course_id, 1), "ai_review"),
                 (AiLearningGeneratedDay, day_id, lambda db: generation_review_service.review_day_content(db, self.uid, 5), "ai_review")]
        for model_class, row_id, call, field in cases:
            def review_model(*a, **k):
                self.assert_model_has_no_transaction()
                with self.sessions() as concurrent:
                    row = concurrent.get(model_class, row_id)
                    row.generation_version += 1
                    concurrent.commit()
                return review
            with mock.patch("app.services.generation_review_service._call_review_llm", side_effect=review_model):
                with self.sessions() as db:
                    with self.assertRaises(ReviewContentChangedError):
                        call(db)
            with self.sessions() as db:
                self.assertEqual(getattr(db.get(model_class, row_id), field), {})

    def test_startup_invalidates_claimed_jobs_and_ready_revision(self):
        from app.services.generation_orphan import fail_orphaned_generations
        course_id = self.course("generating")
        day_id = self.generated()
        with self.sessions() as db:
            db.get(CustomCourse, course_id).execution_token = "old-executor"
            db.get(AiLearningGeneratedDay, day_id).execution_token = "old-executor"
            db.add(CustomCourseLesson(course_id=course_id, user_id=self.uid, day=1, status="ready",
                execution_token="revision", generation_version=4, **lesson()))
            db.commit()
            fail_orphaned_generations(db)
            self.assertEqual(db.get(CustomCourse, course_id).status, "draft")
            self.assertIsNone(db.get(CustomCourse, course_id).execution_token)
            self.assertEqual(db.get(AiLearningGeneratedDay, day_id).status, "failed")
            ready = db.query(CustomCourseLesson).filter_by(course_id=course_id).one()
            self.assertEqual(ready.status, "ready")
            self.assertEqual(ready.generation_version, 5)
            self.assertIsNone(ready.execution_token)

    def test_course_model_waits_release_connection(self):
        # Synchronous generation/revision and reviews release real pool connections.
        course_id = self.course("generating")
        def outline(*a, **k):
            self.assert_model_has_no_transaction()
            return make_outline(), make_outline()
        with mock.patch.object(custom_course_service, "_generate_outline", side_effect=outline):
            with self.sessions() as db:
                custom_course_service.fill_outline(db, self.uid, course_id)
        issues = {"verdict": "warn", "score": 80, "summary": "修订", "issues": [{"target": "题目", "problem": "错误", "suggestion": "调整"}]}
        with self.sessions() as db:
            db.get(CustomCourse, course_id).outline_ai_review = issues
            db.commit()
        with mock.patch.object(custom_course_service, "_generate_outline", side_effect=outline):
            with self.sessions() as db:
                custom_course_service.revise_outline(db, self.uid, course_id)
        with self.sessions() as db:
            custom_course_service.confirm(db, self.uid, course_id)
            view = custom_course_service.start_lesson_generation(db, self.uid, course_id, 1)
        def content(*a, **k):
            self.assert_model_has_no_transaction()
            return lesson()
        with mock.patch("app.services.custom_course_llm.complete_json", side_effect=content):
            with self.sessions() as db:
                custom_course_service.complete_claimed_lesson(db, self.uid, course_id, 1, view["generation_version"])
            with self.sessions() as db:
                custom_course_service.regenerate_lesson(db, self.uid, course_id, 1)
            with self.sessions() as db:
                row = db.query(CustomCourseLesson).filter_by(course_id=course_id, day=1).one()
                row.ai_review = issues
                db.commit()
                custom_course_service.revise_lesson(db, self.uid, course_id, 1)
        review = {"verdict": "warn", "score": 80, "summary": "可用", "issues": []}
        def review_model(*a, **k):
            self.assert_model_has_no_transaction()
            return review
        with mock.patch("app.services.generation_review_service._call_review_llm", side_effect=review_model):
            with self.sessions() as db:
                generation_review_service.review_lesson(db, self.uid, course_id, 1)

    def test_platform_revision_releases_model_connection(self):
        row_id = self.generated("pending_review")
        with self.sessions() as db:
            db.get(AiLearningGeneratedDay, row_id).ai_review = {"issues": [{"target": "题目", "problem": "错误", "suggestion": "调整"}]}
            db.commit()
        def model(*args, **kwargs):
            self.assert_model_has_no_transaction()
            return good()
        with mock.patch.object(ai_learning_service, "derive_unlock", return_value=(5, 5)), \
             mock.patch("app.services.ai_learning_service.complete_json", side_effect=model):
            with self.sessions() as db:
                result = ai_learning_service.revise_day_content(db, self.uid, 5)
                self.assertEqual(result["status"], "pending_review")


class SDKClock(unittest.TestCase):
    def test_accounting_failure_does_not_retry_json_or_review_model(self):
        from app.services import custom_course_llm
        from app.services import generation_review_service as reviews
        with mock.patch.object(custom_course_llm.llm_service, "chat_completion", side_effect=UsageAccountingError()) as call:
            with self.assertRaises(UsageAccountingError):
                custom_course_llm.complete_json("json", "json")
            self.assertEqual(call.call_count, 1)
        client = mock.Mock()
        client.chat_completion.side_effect = UsageAccountingError()
        with mock.patch.object(reviews, "get_review_llm_service", return_value=client), mock.patch.object(reviews, "_call_review_llm_text") as fallback:
            with self.assertRaises(UsageAccountingError):
                reviews._call_review_llm("json", "json")
            fallback.assert_not_called()
            self.assertEqual(client.chat_completion.call_count, 1)
    def test_read_timeout_has_one_wire_attempt_and_clock_bound(self):
        import httpx
        from openai import APITimeoutError
        calls = []
        def timeout(request):
            calls.append(1)
            raise httpx.ReadTimeout("mock", request=request)
        service = LLMService(api_key="mock", base_url="https://mock.invalid/v1", model_name="mock")
        service._client._client.close()
        service._client._client = httpx.Client(transport=httpx.MockTransport(timeout))
        try:
            with self.assertRaises(APITimeoutError):
                service.chat_completion([{"role": "user", "content": "json"}])
        finally:
            service._client.close()
        self.assertEqual(calls, [1])
        self.assertEqual(service._client.max_retries, 0)
        self.assertGreater(GENERATING_TIMEOUT_SECONDS, REQUEST_TIMEOUT.read * 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)

