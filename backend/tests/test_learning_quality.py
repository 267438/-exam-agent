"""学习质量回归：临时空库、LLM 打桩，不读写真实用户库。"""

import asyncio
from datetime import date, timedelta
import importlib
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.business_fixture import configure_database, reset_database
configure_database()

from fastapi import BackgroundTasks, HTTPException
from app.core.database import engine
from sqlalchemy.orm import Session
from app.core.database import Base
import app.models
from app.models.ai_learning import AiLearningChunk, AiLearningProgress, AiLearningReview, PUBLIC_OWNER
from app.models.user import User
from app.repositories.ai_learning_repository import AiLearningRepository
from app.services.ai_learning_parser import parse_markdown
from app.services.learning_contract import day_contract, public_quiz_rules
from app.services.public_course_catalog import get_course
from app.models.ai_learning_generated_day import AiLearningGeneratedDay
from app.services.learning_grading import GradingOutputError, QuizAnswerError, validate_grades
from app.services.ai_learning_service import DayLockedError, ai_learning_service as svc
from app.schemas.ai_learning_schema import QuizSubmitRequest
from app.api.ai_learning import submit_quiz

module = importlib.import_module("app.services.ai_learning_service")


def item(index, judgement="正确"):
    return {"question_index": index, "judgement": judgement, "basis": "原文依据", "reason_type": "无", "correct_conclusion": "原文结论"}


class LearningQualityTests(unittest.TestCase):
    def setUp(self):
        self.engine = engine
        reset_database(self.engine)
        self.db = Session(self.engine)
        for uid in ("quality_a", "quality_b"):
            self.db.add(User(id=uid, display_name=uid, password_hash="unused"))
        docs = Path(__file__).resolve().parents[2] / "docs" / "ai-learning"
        for path in docs.glob("ai-learning-day*.md"):
            doc = parse_markdown(path.read_text(encoding="utf-8"), path.name)
            for c in doc.chunks:
                self.db.add(AiLearningChunk(
                    owner_user_id=PUBLIC_OWNER, course_slug="agent-learning", day=c.day,
                    section_type=c.section_type, anchor=c.anchor, seq=c.seq, title=c.title,
                    content=c.content, options=c.options, is_weak=c.is_weak,
                ))
        self.db.commit()
        self.repo = AiLearningRepository(self.db)
        svc.ensure_user_seeded(self.db, "quality_a")
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def unlock(self, day):
        for d in range(1, day):
            self.repo.save_quiz_result(d, 3, 3, "quality_a")

    def test_invalid_request_never_calls_model_or_writes(self):
        for answers in (
            [{"question_index": 1, "answer": "B"}] * 3,
            [{"question_index": i, "answer": "B"} for i in (1, 2, 4)],
            [{"question_index": i, "answer": ""} for i in (1, 2, 3)],
        ):
            with patch.object(module, "complete_json") as model:
                with self.assertRaises(QuizAnswerError):
                    svc.grade_quiz(self.db, 1, answers, "quality_a")
                model.assert_not_called()
        self.assertIsNone(self.repo.get_progress(1, "quality_a").quiz_score)

    def test_api_invalid_answers_is_400(self):
        request = QuizSubmitRequest(day=1, answers=[{"question_index": 1, "answer": "B"}])
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(submit_quiz(request, BackgroundTasks(), self.db.get(User, "quality_a"), self.db, "agent-learning"))
        self.assertEqual(raised.exception.status_code, 400)

    def test_invalid_model_output_has_no_side_effects(self):
        answers = [{"question_index": i, "answer": "B" if i < 3 else "终止保险"} for i in (1, 2, 3)]
        before = self.db.query(AiLearningReview).count()
        for payload in ({"items": [item(3), item(3)]}, {"items": []}, {"items": [item(4)]}, {"items": [item(3, "通过")]}, {"items": [{**item(3), "basis": ""}]}):
            with patch.object(module, "complete_json", return_value=payload):
                result = svc.grade_quiz(self.db, 1, answers, "quality_a")
            self.assertEqual(result["items"], [])
            self.assertIsNone(self.repo.get_progress(1, "quality_a").quiz_score)
            self.assertEqual(self.db.query(AiLearningReview).count(), before)

    def test_grade_validator_rejects_boolean_and_duplicate_indexes(self):
        for payload in ({"items": [item(True)]}, {"items": [item(1)] * 3}):
            with self.assertRaises(GradingOutputError):
                validate_grades(payload, [1, 2, 3])

    def test_public_choices_are_deterministic_and_answers_hidden(self):
        self.unlock(4)
        with patch.object(module, "complete_json") as model:
            key4 = public_quiz_rules(4, "agent-learning")
            result = svc.grade_quiz(self.db, 4, [{"question_index": i, "answer": key4[i]["answer"]} for i in (1, 2, 3)], "quality_a")
            model.assert_not_called()
        self.assertEqual(result["score"], 3)
        quiz = svc.get_quiz(self.db, "quality_a", 4)
        self.assertFalse(quiz["answer_exposed"])
        self.assertTrue(all("answer" not in q and "explanation" not in q for q in quiz["questions"]))

    def test_model_only_receives_free_question_and_exercise_material(self):
        key1 = public_quiz_rules(1, "agent-learning")
        answers = [{"question_index": 1, "answer": key1[1]["answer"]}, {"question_index": 2, "answer": key1[2]["answer"]}, {"question_index": 3, "answer": "零金额应通过，缺失值保留null，只拒绝负金额"}]
        with patch.object(module, "complete_json", return_value={"items": [item(3, "部分正确")]}) as model:
            result = svc.grade_quiz(self.db, 1, answers, "quality_a")
        self.assertEqual(result["score"], 2.5)
        self.assertIn("练习目标", model.call_args.args[0])
        self.assertIn("原代码同时拒绝合法的0分和缺失值null", model.call_args.args[1])
        self.assertNotIn("### 第 1 题（题库原文）", model.call_args.args[1])

    def test_generation_answer_key_is_used(self):
        from app.models.ai_learning_generated_day import AiLearningGeneratedDay, STATUS_ACTIVE
        self.unlock(5)
        self.db.query(AiLearningChunk).filter(
            AiLearningChunk.owner_user_id == PUBLIC_OWNER, AiLearningChunk.day == 5,
        ).delete(synchronize_session=False)
        self.db.add(AiLearningGeneratedDay(user_id="quality_a", day=5, course_slug="agent-learning", status=STATUS_ACTIVE, quiz=[{"answer": "D", "explanation": "已确认答案"}] * 3))
        for i in range(3):
            self.db.add(AiLearningChunk(owner_user_id="quality_a", day=5, course_slug="agent-learning", section_type="question", anchor=f"gen:q:{i}", seq=i, content="测试", options=[{"key": k, "text": k} for k in "ABCD"]))
        self.db.commit()
        with patch.object(module, "complete_json") as model:
            result = svc.grade_quiz(self.db, 5, [{"question_index": i, "answer": "D"} for i in (1, 2, 3)], "quality_a")
            model.assert_not_called()
        self.assertEqual(result["score"], 3)

    def test_teaching_limit_is_always_server_derived(self):
        self.assertTrue(all(h.day <= 1 for h in svc.search(self.db, "HNSW IVF", "quality_a")))
        block, hits = svc.build_knowledge_block(self.db, "HNSW IVF 向量检索", "quality_a", with_progress=False)
        self.assertTrue(all(h.day <= 1 for h in hits))
        self.assertIn("当前可教学上限：Day 1", block)
        self.unlock(4)
        _, hits = svc.build_knowledge_block(self.db, "HNSW IVF", "quality_a")
        self.assertTrue(any(h.day == 4 for h in hits))
        block, hits = svc.build_knowledge_block(self.db, "HNSW IVF", "quality_b", with_progress=False)
        self.assertTrue(all(h.day <= 1 for h in hits))
        self.assertIn("Day 1", block)

    def test_day_two_reviews_created_only_on_submission(self):
        self.unlock(2)
        def count():
            return self.db.query(AiLearningReview).join(AiLearningChunk).filter(AiLearningReview.user_id == "quality_a", AiLearningChunk.day == 2).count()
        svc.get_lesson(self.db, "quality_a", 2)
        self.assertEqual(count(), 0)
        with patch.object(module, "complete_json", return_value={"items": [item(3, "无法判定")]}):
            key2 = public_quiz_rules(2, "agent-learning")
            result = svc.grade_quiz(self.db, 2, [{"question_index": 1, "answer": key2[1]["answer"]}, {"question_index": 2, "answer": key2[2]["answer"]}, {"question_index": 3, "answer": "解释"}], "quality_a")
        self.assertEqual(result["score"], 2)
        self.assertEqual(count(), 3)
        self.assertEqual(result["persisted"], 0)

    def test_review_outcomes_retries_and_not_due(self):
        card = self.db.query(AiLearningReview).filter_by(user_id="quality_a").first()
        with self.assertRaises(ValueError):
            self.repo.complete_review(card.chunk_id, "quality_a")
        card.due_date = date.today().isoformat()
        card.interval_days = 4
        self.db.commit()
        self.repo.complete_review(card.chunk_id, "quality_a", outcome="forgot")
        self.assertEqual(card.interval_days, 1)
        self.assertTrue(card.is_weak)
        self.repo.complete_review(card.chunk_id, "quality_a", outcome="remembered")
        self.assertEqual(card.interval_days, 1)
        self.assertEqual(card.review_count, 1)
        self.assertIsNone(svc.complete_review(self.db, card.chunk_id, "quality_b"))
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.repo.complete_review(card.chunk_id, "quality_a", reviewed_on=tomorrow, outcome="partial")
        self.assertEqual(card.interval_days, 1)

    def test_contract_evidence_isolated_and_readonly(self):
        contract = day_contract(1, "agent-learning")
        evidence = svc.submit_practice(self.db, "quality_a", 1, "agent-learning", "java LearningWorkbench", "本地运行正常路径和预算上限用例，退出码 0。", [1, 2])
        lesson = svc.get_lesson(self.db, "quality_a", 1)
        self.assertEqual(lesson["practice_evidence"], evidence)
        self.assertIsNone(svc.get_lesson(self.db, "quality_b", 1)["practice_evidence"])
        self.assertIsNone(self.repo.get_progress(1, "quality_a").quiz_score)
        with self.assertRaises(ValueError):
            svc.submit_practice(self.db, "quality_a", 1, "agent-learning", "test", "足够长的结果说明用来检查缺少验收项的输入必须拒绝。", [1])
        with self.assertRaises(DayLockedError):
            svc.submit_practice(self.db, "quality_b", 2, "agent-learning", "test", "不应保存到尚未解锁的另一天个人学习记录中。", [1, 2])
        self.assertEqual(len(contract["checks"]), 2)

    def test_generation_receives_contract_previous_lesson_and_own_evidence(self):
        self.unlock(5)
        prompt = svc._render_day_prompt(self.db, "quality_a", 5)
        self.assertIn("Retriever.search", prompt)
        self.assertIn("未提交，不能假定实战完成", prompt)
        self.assertIn("Embedding", prompt)
        self.assertIn("10 条查询", prompt)

    def test_contract_covers_all_days_and_quiz_hides_answers(self):
        for day in range(1, 26):
            contract = day_contract(day, "agent-learning")
            self.assertTrue(contract["objectives"])
            self.assertEqual(len(contract["checks"]), 2)
        quiz = svc.get_quiz(self.db, "quality_a")
        self.assertFalse(quiz["answer_exposed"])
        self.assertTrue(all("answer" not in q for q in quiz["questions"]))

    def test_all_public_lessons_grade_without_model_and_finish_at_25(self):
        self.unlock(5)
        with patch.object(module, "complete_json") as model:
            for day in range(5, 26):
                lesson = svc.get_lesson(self.db, "quality_a", day)
                self.assertEqual(lesson["knowledge_count"], 3)
                self.assertEqual(lesson["generation_status"], "active")
                quiz = svc.get_quiz(self.db, "quality_a", day)
                self.assertEqual(len(quiz["questions"]), 3)
                self.assertTrue(all(len(q["options"]) == 4 for q in quiz["questions"]))
                self.assertTrue(all("answer" not in q for q in quiz["questions"]))
                rules = public_quiz_rules(day, "agent-learning")
                self.assertEqual(set(rules), {1, 2, 3})
                result = svc.grade_quiz(self.db, day, [
                    {"question_index": i, "answer": rules[i]["answer"]} for i in (1, 2, 3)
                ], "quality_a")
                self.assertEqual(result["score"], 3)
                self.assertEqual(result["next_day"], day + 1 if day < 25 else None)
            model.assert_not_called()
        self.assertEqual(svc.get_current_quiz_day(self.db, "quality_a"), (25, True))

    def test_public_course_supersedes_legacy_generated_without_deleting_it(self):
        self.unlock(5)
        for kind in ("knowledge", "question"):
            self.db.add(AiLearningChunk(
                owner_user_id="quality_a", origin="user", course_slug="agent-learning",
                day=5, section_type=kind, anchor=f"gen:quality_a:5:{kind}:1",
                seq=1, title="旧私有稿", content="legacy_only_marker",
            ))
        self.db.add(AiLearningChunk(
            owner_user_id="quality_a", origin="user", course_slug="agent-learning",
            day=5, section_type="knowledge", anchor="user:own-material", seq=99,
            title="自己的资料", content="own_material_marker",
        ))
        old = AiLearningGeneratedDay(user_id="quality_a", day=5, status="failed")
        self.db.add(old)
        self.db.commit()
        before = self.db.query(AiLearningChunk).count()
        with patch.object(module, "complete_json") as model:
            lesson = svc.get_lesson(self.db, "quality_a", 5)
            self.assertEqual(lesson["generation_status"], "active")
            self.assertEqual(len(svc.get_quiz(self.db, "quality_a", 5)["questions"]), 3)
            self.assertFalse(any("legacy_only_marker" in s["content"] for s in lesson["sections"]))
            self.assertTrue(any("own_material_marker" in s["content"] for s in lesson["sections"]))
            self.assertEqual(svc.generate_day_content(self.db, "quality_a", 5)["status"], "active")
            model.assert_not_called()
        from app.services.retriever import Retriever
        index = Retriever()
        hits = index.search(self.db, "legacy_only_marker", user_id="quality_a", top_k=100, max_day=5)
        self.assertFalse(any(h.anchor.startswith("gen:") for h in hits))
        legacy = self.db.query(AiLearningChunk).filter(AiLearningChunk.anchor.like("gen:%")).first()
        self.assertIsNotNone(self.repo.get_chunk(legacy.id, "quality_a"))
        self.assertIsNone(self.repo.get_chunk(legacy.id, "quality_b"))
        self.assertEqual(self.db.query(AiLearningChunk).count(), before)
        self.assertEqual(old.status, "failed")

    def test_generated_quiz_rules_remain_when_public_day_is_absent(self):
        self.db.query(AiLearningChunk).filter(
            AiLearningChunk.owner_user_id == PUBLIC_OWNER, AiLearningChunk.day == 5,
        ).delete(synchronize_session=False)
        self.db.add(AiLearningGeneratedDay(
            user_id="quality_a", day=5, status="active",
            quiz=[{"answer": "D", "explanation": "私有题判据"}],
        ))
        self.db.commit()
        self.assertEqual(svc._quiz_rules(self.repo, "quality_a", 5, "agent-learning")[1]["answer"], "D")

    def test_lesson_and_generation_share_teaching_contract(self):
        lesson = svc.get_lesson(self.db, "quality_a", 1)
        self.assertIn("E6", lesson["project_contract"]["transfer_task"])
        self.assertTrue(lesson["project_contract"]["extensions"])
        self.unlock(7)
        prompt = svc._render_day_prompt(self.db, "quality_a", 7)
        self.assertIn(day_contract(7, "agent-learning")["checkpoint"], prompt)
        self.assertIn(day_contract(7, "agent-learning")["transfer_task"], prompt)
        self.assertIn("Mock为必修", prompt)
        self.assertIn("Rerank不能补回", prompt)
        self.assertNotIn("{{course_contract}}", prompt)
        self.assertEqual(day_contract(1, "java-basics"), {})

    def test_old_practice_evidence_is_not_current_acceptance(self):
        self.unlock(5)
        row = self.repo.get_progress(4, "quality_a")
        row.practice_evidence = {"contract_version": 2, "command": "java demo", "result": "历史记录"}
        self.db.commit()
        prompt = svc._render_day_prompt(self.db, "quality_a", 5)
        self.assertIn("历史版本自评，当前验收项未重新核对", prompt)
        self.assertIn("历史记录", prompt)
        self.assertEqual(row.practice_evidence["contract_version"], 2)
        row.practice_evidence = {**row.practice_evidence, "contract_version": day_contract(4, "agent-learning")["version"]}
        self.db.commit()
        self.assertNotIn("历史版本自评，当前验收项未重新核对", svc._render_day_prompt(self.db, "quality_a", 5))

    def test_stale_session_cannot_advance_same_review_twice(self):
        card = self.db.query(AiLearningReview).filter_by(user_id="quality_a").first()
        card.due_date = date.today().isoformat()
        self.db.commit()
        with Session(self.engine) as other:
            other_repo = AiLearningRepository(other)
            stale = other_repo.get_review(card.chunk_id, "quality_a")
            self.repo.complete_review(card.chunk_id, "quality_a", outcome="forgot")
            other_repo.complete_review(card.chunk_id, "quality_a", outcome="remembered")
            self.assertEqual(stale.review_count, 1)
            self.assertEqual(stale.interval_days, 1)
            self.assertTrue(stale.is_weak)

    def test_backfill_is_readonly_then_idempotent(self):
        from scripts.backfill_learning_reviews import backfill
        from tests.business_fixture import legacy_sqlite_database
        from sqlalchemy import select
        self.repo.save_quiz_result(2, 2, 3, "quality_a")
        snapshot = {table.name: self.db.execute(select(table).order_by(*table.primary_key.columns)).mappings().all()
                    for table in Base.metadata.sorted_tables}
        if self.engine.dialect.name == "postgresql":
            for dry_run in (True, False):
                with self.assertRaisesRegex(RuntimeError, "only supports SQLite"):
                    backfill(self.db, dry_run)
            after = {table.name: self.db.execute(select(table).order_by(*table.primary_key.columns)).mappings().all()
                     for table in Base.metadata.sorted_tables}
            self.assertEqual(snapshot, after)  # legacy refusal cannot mutate any table
        # This one historical CLI contract is explicitly tested with synthetic
        # sqlite-legacy data. All learning business assertions still run on PG.
        with legacy_sqlite_database(mode="sqlite-legacy") as legacy:
            with legacy.begin() as connection:
                for table in Base.metadata.sorted_tables:
                    rows = [dict(row) for row in snapshot[table.name]]
                    if rows:
                        connection.execute(table.insert(), rows)
            with Session(legacy) as db:
                repo = AiLearningRepository(db)
                before = db.query(AiLearningReview).count()
                missing = backfill(db, True)
                self.assertGreater(missing, 0)
                self.assertEqual(db.query(AiLearningReview).count(), before)
                self.assertEqual(backfill(db, False), missing)
                self.assertEqual(backfill(db, False), 0)
                self.assertEqual(repo.get_progress(2, "quality_a").quiz_score, 2)

    def test_repeated_full_score_does_not_extend_review(self):
        answers = [{"question_index": i, "answer": "B" if i < 3 else "最大步数和超时"} for i in (1, 2, 3)]
        with patch.object(module, "complete_json", return_value={"items": [item(3)]}):
            svc.grade_quiz(self.db, 1, answers, "quality_a")
            intervals = [(r.id, r.interval_days, r.due_date) for r in self.db.query(AiLearningReview).all()]
            svc.grade_quiz(self.db, 1, answers, "quality_a")
        self.assertEqual(intervals, [(r.id, r.interval_days, r.due_date) for r in self.db.query(AiLearningReview).all()])


    def test_java_basics_answer_keys_match_published_options(self):
        docs = Path(__file__).resolve().parents[2] / "docs" / "public-courses" / "java-basics"
        pattern = get_course("java-basics").title_pattern
        for day in range(1, 13):
            name = f"day-{day:02d}.md"
            doc = parse_markdown((docs / name).read_text(encoding="utf-8"), name, title_pattern=pattern)
            questions = {c.anchor: c for c in doc.chunks if c.section_type == "question"}
            rules = public_quiz_rules(day, "java-basics")
            self.assertEqual(sorted(rules), [1, 2], f"day {day}: 选择题答案应只覆盖第 1、2 题")
            for num, rule in rules.items():
                self.assertEqual(rule["type"], "choice")
                chunk = questions[f"day{day:02d}:question:{num}"]
                keys = [o["key"] for o in chunk.options]
                self.assertEqual(keys, ["A", "B", "C", "D"], f"day {day} Q{num}: 选项应为 A-D")
                self.assertIn(rule["answer"], keys, f"day {day} Q{num}: 答案字母不在讲义选项中")

    def test_public_quiz_rules_unknown_course_stays_empty(self):
        self.assertEqual(public_quiz_rules(1, "unknown-course"), {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
