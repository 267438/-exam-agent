"""专项回归：临时空库+合成人工审核清单；不改真实题库、不调用厂商模型。"""
import copy
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEMP = tempfile.TemporaryDirectory(prefix="exam_learning_test_")
from tests.business_fixture import configure_database, reset_database
configure_database()

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from app.core.database import Base, SessionLocal, engine
from app.models.user import User
from app.models.exam_learning import ExamAttempt, ExamPlan, ExamTask
from app.models.wrong_question import WrongQuestion
from app.main import create_app
from app.services.exam_content import CONTENT_DIR, ExamContent, digest, validate_package
from app.services.exam_guide import GUIDE_DIR, digest as guide_digest, exam_guide
from app.services.exam_learning_service import exam_learning_service as service
from app.services.security import issue_token
from app.schemas.exam_schema import Target
from app.services import exam_rules as rules

PACKAGE = json.loads((CONTENT_DIR / "content.json").read_text(encoding="utf-8"))
TEST_CONTENT = Path(TEMP.name) / "content"
TEST_CONTENT.mkdir()
(TEST_CONTENT / "content.json").write_text(json.dumps(PACKAGE, ensure_ascii=False), encoding="utf-8")
RELEASE = {"questions": {q["id"]: {"sha256": digest(q), "reviewer": "synthetic-test-fixture", "human_reviewed": True, "reviewed_at": "2026-10-09"} for q in PACKAGE["questions"]},
           "lessons": {l["skill_id"]: {"sha256": digest(l), "reviewer": "synthetic-test-fixture", "human_reviewed": True, "reviewed_at": "2026-10-09"} for l in PACKAGE["lessons"]}}
service.content = ExamContent(TEST_CONTENT)
TARGET = Target().model_dump()


class ExamTest(unittest.TestCase):
    def setUp(self):
        reset_database(engine)
        with SessionLocal() as db:
            db.add_all([User(id="exam-a", display_name="A", password_hash="unused", is_active=True),
                        User(id="exam-b", display_name="B", password_hash="unused", is_active=True)])
            db.commit()
        (TEST_CONTENT / "content.json").write_text(json.dumps(PACKAGE, ensure_ascii=False), encoding="utf-8")
        (TEST_CONTENT / "release.json").write_text(json.dumps(RELEASE), encoding="utf-8")
        self.client = TestClient(create_app())
        self.headers = {"Authorization": "Bearer " + issue_token("exam-a")}
        self.b_headers = {"Authorization": "Bearer " + issue_token("exam-b")}
        self.clock = datetime(2026, 10, 9, 10)
        self.now_patch = patch.object(rules, "now", side_effect=lambda: self.clock)
        self.now_patch.start()
        self.addCleanup(self.now_patch.stop)
        self.addCleanup(self.client.close)

    def get(self, path, **kwargs):
        return self.client.get("/api/exam/" + path, headers=kwargs.pop("headers", self.headers), **kwargs)

    def post(self, path, body=None, **kwargs):
        return self.client.post("/api/exam/" + path, json=body, headers=kwargs.pop("headers", self.headers), **kwargs)

    def enroll(self):
        preview = self.post("plans/preview", TARGET)
        self.assertEqual(preview.status_code, 200, preview.text)
        body = {"target": TARGET, "basis": preview.json()["basis"], "idempotency_key": "confirm-001"}
        response = self.post("plans/confirm", body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), body

    def answer(self, task_id, q, correct=True, **overrides):
        full = next(item for item in PACKAGE["questions"] if item["id"] == q["id"])
        body = {"question_id": q["id"], "submission_id": f"answer-{task_id}-{q['id']}",
                "answer": full["answer"] if correct else next(o["key"] for o in full["options"] if o["key"] != full["answer"]),
                "elapsed_seconds": 60, "timing_valid": True, **overrides}
        response = self.post(f"tasks/{task_id}/attempts", body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), body

    def task_of(self, kind):
        return next(t for t in self.get("today").json()["tasks"] if t["kind"] == kind)

    def test_content_audit_and_answer_integrity(self):
        validate_package(PACKAGE)
        self.assertEqual(len(PACKAGE["questions"]), 60)
        invalid = copy.deepcopy(PACKAGE)
        invalid["questions"][0]["answer"] = "D"
        with self.assertRaises(ValueError):
            validate_package(invalid)
        (TEST_CONTENT / "release.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.get("catalog").json()["available_questions"], 0)
        self.assertEqual(self.post("plans/preview", TARGET).status_code, 503)
        self.assertEqual(self.post("diagnostics", {"idempotency_key": "diagnostic-001"}).status_code, 503)

    def test_auth_and_strict_inputs(self):
        self.assertEqual(self.client.get("/api/exam/catalog").status_code, 401)
        for extra in [{"user_id": "exam-b"}, {"correct": True}, {"score": 100}]:
            self.assertEqual(self.post("plans/preview", {**TARGET, **extra}).status_code, 422)
        self.assertEqual(self.post("plans/preview", {**TARGET, "weekly_minutes": [10] * 7}).status_code, 422)

    def test_readonly_and_not_started(self):
        self._use_guide_copy(published=False)
        with SessionLocal() as db:
            before = [tuple(row) for row in db.execute(text("SELECT * FROM users ORDER BY id"))]
        for _ in range(3):
            self.assertEqual(self.get("today").json()["status"], "not_started")
            self.get("progress")
            self.get("catalog")
            guide = self.get("guide")
            self.assertEqual(guide.status_code, 200, guide.text)
            self.assertFalse(guide.json()["available"])
            self.assertEqual(guide.json()["sections"], [])
            self.assertEqual(guide.json()["facts"], [])
            self.client.get("/api/today", headers=self.headers)
        with SessionLocal() as db:
            self.assertEqual(before, [tuple(row) for row in db.execute(text("SELECT * FROM users ORDER BY id"))])
            self.assertEqual(len(list(db.scalars(select(ExamTask)))), 0)
            self.assertEqual(len(list(db.scalars(select(ExamPlan)))), 0)
        self.assertFalse(any(t["kind"] == "exam_session" for t in self.client.get("/api/today", headers=self.headers).json()["todos"]))

    def _snapshot(self):
        with SessionLocal() as db:
            return {
                name: [tuple(row) for row in db.execute(text(f"SELECT * FROM {name} ORDER BY id"))]
                for name in ("users", "exam_plan", "exam_task", "exam_attempt")
            }

    def _use_guide_copy(self, published=False, raw=None):
        directory = Path(TEMP.name) / "exam-guide-http"
        if directory.exists():
            for child in directory.iterdir():
                child.unlink()
        else:
            directory.mkdir()
        guide_raw = raw if raw is not None else (GUIDE_DIR / "guide.json").read_text(encoding="utf-8")
        (directory / "guide.json").write_text(guide_raw, encoding="utf-8")
        if published:
            package = json.loads(guide_raw)
            (directory / "release.json").write_text(json.dumps({
                "sha256": guide_digest(package), "reviewer": "synthetic-test-fixture",
                "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00+08:00",
            }), encoding="utf-8")
        previous = exam_guide.directory
        exam_guide.directory = directory
        self.addCleanup(lambda: setattr(exam_guide, "directory", previous))
        return directory

    def test_guide_is_readonly_for_both_plan_states(self):
        self.assertEqual(self.client.get("/api/exam/guide").status_code, 401)
        self._use_guide_copy(published=False)
        before = self._snapshot()
        hidden = self.get("guide")
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertFalse(hidden.json()["available"])
        self.assertEqual(hidden.json()["sections"], [])
        self.assertEqual(hidden.json()["facts"], [])
        self.assertEqual(before, self._snapshot())
        self.assertFalse(any(item["kind"] == "exam_session" for item in self.client.get("/api/today", headers=self.headers).json()["todos"]))

        self._use_guide_copy(published=True)
        question_release = TEST_CONTENT / "release.json"
        question_raw = question_release.read_text(encoding="utf-8")
        question_release.unlink()
        try:
            self.assertEqual(self.get("catalog").json()["available_questions"], 0)
            published = self.get("guide")
        finally:
            question_release.write_text(question_raw, encoding="utf-8")
        self.assertEqual(published.status_code, 200, published.text)
        self.assertTrue(published.json()["available"])
        self.assertEqual(len(published.json()["sections"]), 5)
        self.assertEqual(before, self._snapshot())

        directory = self._use_guide_copy(raw="{")
        broken = self.get("guide")
        self.assertEqual(broken.status_code, 503, broken.text)
        self.assertEqual(broken.json()["detail"], "须知内容暂不可用")
        self.assertNotIn("guide.json", broken.text)
        self.assertNotIn(str(directory), broken.text)
        self.assertEqual(self.get("catalog").status_code, 200)
        self.assertEqual(self.get("today").status_code, 200)
        self.assertEqual(self.get("progress").status_code, 200)
        self.assertEqual(before, self._snapshot())

        self.enroll()
        task = self.task_of("practice")
        question = self.post(f"tasks/{task['id']}/start").json()["questions"][0]
        self.answer(task["id"], question)
        self._use_guide_copy(published=True)
        started = self._snapshot()
        home = self.client.get("/api/today", headers=self.headers).json()
        self.assertTrue(any(item["kind"] == "exam_session" for item in home["todos"]))
        again = self.get("guide")
        self.assertEqual(again.status_code, 200, again.text)
        self.assertTrue(again.json()["available"])
        self.assertEqual(started, self._snapshot())
        self.assertEqual(home["todos"], self.client.get("/api/today", headers=self.headers).json()["todos"])

    def test_preview_no_answers_and_confirmation_idempotency(self):
        plan, body = self.enroll()
        for payload in [self.post("plans/preview", TARGET).json(), plan]:
            encoded = json.dumps(payload)
            self.assertNotIn('"answer"', encoded)
            self.assertNotIn('"analysis"', encoded)
            self.assertNotIn('"_tasks"', encoded)
        self.assertEqual(self.post("plans/confirm", body).json()["id"], plan["id"])
        conflict = self.post("plans/confirm", {**body, "target": {**TARGET, "daily_minutes": 20}})
        self.assertEqual(conflict.status_code, 409)
        home = self.client.get("/api/today", headers=self.headers).json()
        # 首页集成后必须有入口；没有则此断言会捕获遗漏。
        self.assertTrue(any(t["kind"] == "exam_session" for t in home["todos"]))

    def test_ownership_all_task_actions(self):
        plan, _ = self.enroll()
        task = self.task_of("practice")
        self.assertEqual(self.get(f"tasks/{task['id']}", headers=self.b_headers).status_code, 404)
        for suffix, body in [("start", None), ("actions", {"action": "pause"}),
                             ("hints", {"question_id": "reading-05", "level": 1}),
                             ("attempts", {"question_id": "reading-05", "answer": "A", "submission_id": "foreign-key"})]:
            self.assertEqual(self.post(f"tasks/{task['id']}/{suffix}", body, headers=self.b_headers).status_code, 404)
        self.assertEqual(self.post(f"plans/{plan['id']}/adjust", {"mode": "preview", "reason": "time", "daily_minutes": 20, "expected_revision": 1}, headers=self.b_headers).status_code, 404)

    def test_submit_hints_skips_archive_and_resume(self):
        self.enroll()
        task = self.task_of("practice")
        data = self.post(f"tasks/{task['id']}/start").json()
        self.assertNotIn('"answer"', json.dumps(data))
        q = data["questions"][0]
        self.assertEqual(self.post(f"tasks/{task['id']}/actions", {"action": "complete"}).status_code, 409)
        self.post(f"tasks/{task['id']}/hints", {"question_id": q["id"], "level": 3})
        saved, body = self.answer(task["id"], q, correct=False)
        self.assertTrue(saved["feedback"]["assisted"])
        self.assertFalse(saved["feedback"]["archive_pending"])
        self.assertEqual(self.post(f"tasks/{task['id']}/attempts", body).status_code, 200)
        self.assertEqual(self.post(f"tasks/{task['id']}/attempts", {**body, "submission_id": "different-key"}).status_code, 409)
        self.post(f"tasks/{task['id']}/actions", {"action": "pause"})
        self.assertEqual(self.post(f"tasks/{task['id']}/attempts", {**body, "question_id": data["questions"][1]["id"]}).status_code, 409)
        self.post(f"tasks/{task['id']}/actions", {"action": "resume"})
        skipped, _ = self.answer(task["id"], data["questions"][1], answer=None, skipped=True)
        self.assertIsNone(skipped["feedback"]["correct"])
        with SessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(WrongQuestion)))), 1)
            self.assertFalse(list(db.scalars(select(ExamAttempt)))[-1].timing_valid)

    def test_twenty_minute_adjustment_and_revision(self):
        plan, _ = self.enroll()
        body = {"mode": "preview", "reason": "time", "daily_minutes": 20, "expected_revision": 1}
        preview = self.post(f"plans/{plan['id']}/adjust", body)
        self.assertEqual(preview.status_code, 200, preview.text)
        confirm = {**body, "mode": "confirm", "basis": preview.json()["basis"], "idempotency_key": "adjust-20-min"}
        response = self.post(f"plans/{plan['id']}/adjust", confirm)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["revision"], 2)
        self.assertEqual(self.post(f"plans/{plan['id']}/adjust", confirm).status_code, 200)
        today = self.get("today").json()
        self.assertEqual(today["budget"], 20)
        self.assertEqual(sum(t["estimated_minutes"] for t in today["tasks"]), 20)
        self.assertEqual(sorted(t["estimated_minutes"] for t in today["tasks"]), [5, 5, 10])
        self.assertEqual([t["kind"] for t in today["tasks"]], ["recall", "practice", "summary"])
        self.assertEqual(self.post(f"plans/{plan['id']}/adjust", body).status_code, 409)

    def test_fourteen_days_and_delayed_review(self):
        self.enroll()
        for offset in range(14):
            self.clock = datetime(2026, 10, 9, 10) + timedelta(days=offset)
            today = self.get("today").json()
            self.assertLessEqual(sum(t["estimated_minutes"] for t in today["tasks"] if t["status"] != "completed"), today["budget"])
            for task in today["tasks"]:
                if task["status"] == "completed":
                    continue
                data = self.post(f"tasks/{task['id']}/start")
                self.assertEqual(data.status_code, 200, data.text)
                data = data.json()
                if data["recall_required"]:
                    self.assertFalse(data["questions"])
                    data = self.post(f"tasks/{task['id']}/actions", {"action": "recall", "text": "先找比较起点"}).json()
                for q in data["questions"]:
                    self.answer(task["id"], q)
                if not data["questions"] and data["status"] != "completed":
                    self.post(f"tasks/{task['id']}/actions", {"action": "complete", "text": "完成"})
        self.assertTrue(self.get("today").json()["expired"])
        with SessionLocal() as db:
            tasks = list(db.scalars(select(ExamTask)))
            self.assertEqual(len({t.task_key for t in tasks}), len(tasks))
            review_attempts = [a for a in db.scalars(select(ExamAttempt)) if a.purpose == "review"]
            self.assertGreaterEqual(len(review_attempts), 2)
        progress = self.get("progress").json()
        self.assertGreaterEqual(progress["skills"][0]["delayed_total"], 2)

    def test_diagnostic_resume_partial_evidence_and_reflection(self):
        first = self.post("diagnostics", {"idempotency_key": "diagnostic-a"}).json()
        self.assertEqual(first["question_count"], 12)
        resumed = self.post("diagnostics", {"idempotency_key": "diagnostic-b"}).json()
        self.assertEqual(first["id"], resumed["id"])
        data = self.post(f"tasks/{first['id']}/start").json()
        q = data["questions"][0]
        result, _ = self.answer(first["id"], q, correct=False)
        self.assertEqual(result["feedback"]["error_reason"], "待确认")
        response = self.post(f"tasks/{first['id']}/attempts/{q['id']}/reflection", {"error_reason": "审题失误"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["questions"][0]["feedback"]["error_reason_source"], "user")
        self.assertEqual(self.get("progress").json()["recent_attempts"][0]["error_reason"], "审题失误")
        self.assertTrue(self.get("progress").json()["skills"][0]["sample_insufficient"])
        self.enroll()  # 只答一题也允许进入一周，不强制交完整诊断。
        with SessionLocal() as db:
            attempt = db.scalar(select(ExamAttempt))
            self.assertEqual(attempt.error_reason, "待确认")  # 原始证据不可覆盖。

    def test_gets_emit_no_dml_and_stale_preview(self):
        from sqlalchemy import event
        plan, _ = self.enroll()
        task = self.task_of("practice")
        mutations = []
        def observe(_conn, _cursor, statement, _params, _context, _many):
            if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
                mutations.append(statement)
        event.listen(engine, "before_cursor_execute", observe)
        try:
            for path in ("today", "progress", "catalog", f"tasks/{task['id']}"):
                self.assertEqual(self.get(path).status_code, 200)
            self.assertEqual(self.client.get("/api/today", headers=self.headers).status_code, 200)
            self.assertEqual(mutations, [])
        finally:
            event.remove(engine, "before_cursor_execute", observe)
        body = {"mode": "preview", "reason": "time", "daily_minutes": 20, "expected_revision": plan["revision"]}
        preview = self.post(f"plans/{plan['id']}/adjust", body).json()
        self.post(f"tasks/{task['id']}/start")
        response = self.post(f"plans/{plan['id']}/adjust", {**body, "mode": "confirm", "basis": preview["basis"], "idempotency_key": "stale-preview-001"})
        self.assertEqual(response.status_code, 409)

    def test_completed_time_and_review_cap(self):
        plan, _ = self.enroll()
        recall = self.task_of("recall")
        self.post(f"tasks/{recall['id']}/start")
        self.post(f"tasks/{recall['id']}/actions", {"action": "recall", "text": "比较单位与时期"})
        body = {"mode": "preview", "reason": "time", "daily_minutes": 20, "expected_revision": 1}
        preview = self.post(f"plans/{plan['id']}/adjust", body).json()
        self.assertEqual(self.post(f"plans/{plan['id']}/adjust", {**body, "mode": "confirm", "basis": preview["basis"], "idempotency_key": "completed-budget-001"}).status_code, 200)
        self.assertLessEqual(sum(t["estimated_minutes"] for t in self.get("today").json()["tasks"]), 20)
        with SessionLocal() as db:
            from app.repositories.exam_repository import ExamRepository
            repo = ExamRepository(db, "exam-a")
            with repo.write():
                for skill in ("reading", "growth", "base"):
                    service._schedule_review(repo, skill, self.clock.date(), 0, self.clock - timedelta(days=1))
        self.clock += timedelta(days=8)
        # 过期计划不补欠账；即使三个技能都到期，复习仍封顶。
        today = self.get("today").json()
        self.assertLessEqual(sum(t["estimated_minutes"] for t in today["tasks"] if t["kind"] == "review"), today["budget"] // 3)

    def test_archive_failure_keeps_answer_and_retry_repairs(self):
        from app.repositories.exam_repository import ExamRepository
        self.enroll()
        task = self.task_of("practice")
        q = self.post(f"tasks/{task['id']}/start").json()["questions"][0]
        with patch.object(ExamRepository, "archive_wrong", side_effect=RuntimeError("fixture archive unavailable")):
            saved, body = self.answer(task["id"], q, correct=False)
            self.assertTrue(saved["feedback"]["persisted"])
            self.assertTrue(saved["feedback"]["archive_pending"])
        retry = self.post(f"tasks/{task['id']}/attempts", body).json()
        self.assertFalse(retry["feedback"]["archive_pending"])
        with SessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(ExamAttempt)))), 1)
            self.assertEqual(len(list(db.scalars(select(WrongQuestion)))), 1)

    def test_review_cap_survives_completion_and_refresh(self):
        from app.repositories.exam_repository import ExamRepository
        target = {**TARGET, "daily_minutes": 20}
        preview = self.post("plans/preview", target).json()
        self.post("plans/confirm", {"target": target, "basis": preview["basis"], "idempotency_key": "review-cap-001"})
        with SessionLocal() as db:
            repo = ExamRepository(db, "exam-a")
            with repo.write():
                for skill in ("reading", "growth", "base"):
                    service._schedule_review(repo, skill, self.clock.date(), 0, self.clock - timedelta(days=1))
        first = [t for t in self.get("today").json()["tasks"] if t["kind"] == "review"]
        self.assertEqual(len(first), 1)
        with SessionLocal() as db:
            excluded = db.scalar(select(ExamTask).where(ExamTask.kind == "review", ExamTask.id != first[0]["id"]))
            self.assertEqual(self.post(f"tasks/{excluded.id}/start").status_code, 409)
        task_id = first[0]["id"]
        self.post(f"tasks/{task_id}/start")
        data = self.post(f"tasks/{task_id}/actions", {"action": "recall", "text": "先比较单位"}).json()
        self.answer(task_id, data["questions"][0])
        for _ in range(3):
            today = self.get("today").json()
            self.assertEqual([t["id"] for t in today["tasks"] if t["kind"] == "review"], [task_id])
            self.assertLessEqual(sum(t["estimated_minutes"] for t in today["tasks"]), 20)

    def test_rest_day_and_next_week_require_confirmation(self):
        target = {**TARGET, "weekly_minutes": [0, 20, 20, 20, 20, 20, 20]}
        preview = self.post("plans/preview", target).json()
        self.assertFalse(any(t["scheduled_date"] == "2026-10-09" for t in preview["tasks"]))
        plan = self.post("plans/confirm", {"target": target, "basis": preview["basis"], "idempotency_key": "rest-week-001"}).json()
        self.assertEqual(self.get("today").json()["tasks"], [])
        self.clock += timedelta(days=8)
        self.assertTrue(self.get("today").json()["expired"])
        body = {"mode": "preview", "reason": "next_week", "daily_minutes": 20, "expected_revision": 1}
        next_week = self.post(f"plans/{plan['id']}/adjust", body).json()
        self.assertEqual(self.get("today").json()["plan"]["id"], plan["id"])
        confirm = {**body, "mode": "confirm", "basis": next_week["basis"], "idempotency_key": "next-week-001"}
        response = self.post(f"plans/{plan['id']}/adjust", confirm)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotEqual(response.json()["id"], plan["id"])
        self.assertEqual(self.post(f"plans/{plan['id']}/adjust", confirm).json()["id"], response.json()["id"])

    def test_three_question_recheck_replaces_recall_within_recovery_budget(self):
        plan, _ = self.enroll()
        self.clock += timedelta(days=8)
        self.assertTrue(self.get("today").json()["suggest_retest"])
        request = {"idempotency_key": "recheck-3-001", "count": 3}
        response = self.post("diagnostics", request)
        self.assertEqual(response.status_code, 200, response.text)
        task = response.json()
        self.assertEqual(task["title"], "3题起点检查")
        self.assertEqual(task["estimated_minutes"], 5)
        self.assertEqual(self.post("diagnostics", {"idempotency_key": "recheck-3-002", "count": 3}).json()["id"], task["id"])
        data = self.post(f"tasks/{task['id']}/start").json()
        self.assertEqual({q["skill_id"] for q in data["questions"]}, {"reading", "growth", "base"})
        for q in data["questions"]:
            self.answer(task["id"], q)
        self.assertFalse(self.get("today").json()["suggest_retest"])
        self.assertEqual(self.post("diagnostics", {"idempotency_key": "recheck-3-003", "count": 3}).status_code, 409)
        body = {"mode": "preview", "reason": "recover", "daily_minutes": 20, "expected_revision": 1}
        preview = self.post(f"plans/{plan['id']}/adjust", body)
        self.assertEqual(preview.status_code, 200, preview.text)
        response = self.post(f"plans/{plan['id']}/adjust", {**body, "mode": "confirm", "basis": preview.json()["basis"], "idempotency_key": "recheck-recover-001"})
        self.assertEqual(response.status_code, 200, response.text)
        today = self.get("today").json()
        self.assertEqual([t["kind"] for t in today["tasks"]], ["diagnostic", "practice", "summary"])
        self.assertEqual(sum(t["estimated_minutes"] for t in today["tasks"]), 20)
        self.assertEqual(today["tasks"][0]["status"], "completed")

    def test_recovery_preserves_started_content(self):
        plan, _ = self.enroll()
        task = self.task_of("practice")
        original = self.post(f"tasks/{task['id']}/start").json()
        self.clock += timedelta(days=8)
        body = {"mode": "preview", "reason": "recover", "daily_minutes": 20, "expected_revision": 1}
        preview = self.post(f"plans/{plan['id']}/adjust", body)
        self.assertEqual(preview.status_code, 200, preview.text)
        response = self.post(f"plans/{plan['id']}/adjust", {**body, "mode": "confirm", "basis": preview.json()["basis"], "idempotency_key": "recover-001"})
        self.assertEqual(response.status_code, 200, response.text)
        recovered = self.get(f"tasks/{task['id']}").json()
        self.assertEqual(original["questions"], recovered["questions"])
        self.assertTrue(recovered["plan_active"])
        self.assertEqual(len(self.get("today").json()["plan"]["change_history"]), 1)
        self.assertLessEqual(sum(t["estimated_minutes"] for t in self.get("today").json()["tasks"]), 20)

    def test_next_week_preview_does_not_replace_unfinished_current_week(self):
        plan, _ = self.enroll()
        before = self.get("today").json()
        body = {"mode": "preview", "reason": "next_week", "daily_minutes": 20, "expected_revision": 1}
        preview = self.post(f"plans/{plan['id']}/adjust", body)
        self.assertEqual(preview.status_code, 200)
        response = self.post(f"plans/{plan['id']}/adjust", {**body, "mode": "confirm", "basis": preview.json()["basis"], "idempotency_key": "early-next-week-001"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.get("today").json(), before)

    def test_content_retirement_excludes_scoring(self):
        self.enroll()
        task = self.task_of("practice")
        data = self.post(f"tasks/{task['id']}/start").json()
        q = data["questions"][0]
        saved, _ = self.answer(task["id"], q)
        release = copy.deepcopy(RELEASE)
        release["questions"].pop(q["id"])
        (TEST_CONTENT / "release.json").write_text(json.dumps(release), encoding="utf-8")
        self.assertEqual(self.get("progress").json()["skills"][0]["independent_total"], 0)
        self.assertFalse(self.get(f"tasks/{task['id']}").json()["questions"][0]["available"])

    def test_concurrent_confirmation_and_submission(self):
        preview = self.post("plans/preview", TARGET).json()
        body = {"target": TARGET, "basis": preview["basis"], "idempotency_key": "concurrent-001"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.post("plans/confirm", body), range(2)))
        self.assertEqual([r.status_code for r in responses], [200, 200], [r.text for r in responses])
        task = self.task_of("practice")
        q = self.post(f"tasks/{task['id']}/start").json()["questions"][0]
        answer = next(item for item in PACKAGE["questions"] if item["id"] == q["id"])["answer"]
        body = {"question_id": q["id"], "answer": answer, "submission_id": "concurrent-answer-001"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.post(f"tasks/{task['id']}/attempts", body), range(2)))
        self.assertEqual([r.status_code for r in responses], [200, 200], [r.text for r in responses])
        with SessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(ExamPlan)))), 1)
            self.assertEqual(len(list(db.scalars(select(ExamAttempt)))), 1)

    def test_evidence_thresholds_and_clock_rules(self):
        skill = PACKAGE["skills"][0]
        attempt = {"skill_id": "reading", "submitted_at": self.clock, "evaluation_status": "valid", "repeat": False,
                   "hint_level": 0, "correct": True, "purpose": "practice", "elapsed_seconds": 60, "timing_valid": True}
        tiny = rules.evidence([{**attempt, "task_id": 1}], [skill], self.clock.date())[0]
        self.assertEqual(tiny["state"], "practicing")
        rows = [{**attempt, "task_id": i // 4 + 1, "correct": i % 4 == 0} for i in range(8)]
        self.assertTrue(rules.evidence(rows, [skill], self.clock.date())[0]["needs_foundation"])
        for minute in (20, 30, 40, 60, 90, 120):
            self.assertEqual(sum(v for _, v in rules.split_budget(minute)), minute)
        self.assertEqual(rules.next_review(0, True, False), (1, 3))
        self.assertEqual(rules.next_review(1, True, True), (1, 3))
        self.assertEqual(rules.next_review(3, False, False), (0, 1))

    def test_coach_failures_preserve_core_flow(self):
        from app.agents.exam_coach_agent import exam_coach_agent
        from app.services.usage_service import usage_service
        from app.core.usage_context import QuotaExceededError
        self.enroll()
        task = self.task_of("practice")
        q = self.post(f"tasks/{task['id']}/start").json()["questions"][0]
        with patch.object(usage_service, "assert_quota", return_value=None), patch.object(exam_coach_agent, "run", side_effect=TimeoutError):
            response = self.post(f"tasks/{task['id']}/coach", {"question_id": q["id"], "message": "分母选谁？"})
            self.assertEqual(response.status_code, 502)
        with patch.object(usage_service, "assert_quota", side_effect=QuotaExceededError(10, 10, "2026-11")):
            self.assertEqual(self.post(f"tasks/{task['id']}/coach", {"question_id": q["id"], "message": "解释"}).status_code, 429)
        result, _ = self.answer(task["id"], q)
        self.assertTrue(result["feedback"]["persisted"])
        self.assertTrue(result["feedback"]["assisted"])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        engine.dispose()
        TEMP.cleanup()
