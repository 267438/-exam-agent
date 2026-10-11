"""
小测「通过后进入下一 Day」的回归测试。

背景（CHG-007）：小测取题原先按「到期复习」选天，Day 3 存在长期未清的薄弱点卡，
导致取题永远停在 Day 3，满分通过后也不会推进到 Day 4。

本测试在**UUID 隔离 PostgreSQL 测试库**上运行，绝不触碰 backend/exam_agent.db 真实数据。
LLM 调用被 monkeypatch 成固定返回「全部正确」，因此无需 API Key、结果确定。

运行：
    cd backend && python tests/test_quiz_progression.py
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)
for output in (sys.stdout, sys.stderr):
    if hasattr(output, "reconfigure"):
        output.reconfigure(encoding="utf-8", errors="replace")

# ---- 必须在 import app.* 之前把 DATABASE_URL 指向副本 ----
from tests.business_fixture import configure_database, LEARNER
configure_database(public_days=4, learner=True)

from app.core.database import SessionLocal  # noqa: E402
from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()
from app.core.database import engine
from tests.sqlite_schema_fixture import align_test_schema
align_test_schema(engine)
from app.models.ai_learning import AiLearningChunk, AiLearningProgress, AiLearningReview  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.repositories.ai_learning_repository import (  # noqa: E402
    REVIEW_INTERVALS,
    WEAK_INTERVAL_CAP,
    AiLearningRepository,
)
from app.services import llm_service as llm_module  # noqa: E402

# CHG-010：user_id 必填，本测试使用明确的合成学习者。
TEST_USER = LEARNER
from app.services.ai_learning_service import DayLockedError, ai_learning_service  # noqa: E402

FAILURES: list[str] = []


def check(label: str, actual, expected) -> None:
    """断言并打印。"""
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def all_correct_json(total: int) -> str:
    """构造「全部正确」的判分 JSON。"""
    return json.dumps(
        {
            "items": [
                {
                    "question_index": i,
                    "judgement": "正确",
                    "basis": "测试桩：对照知识点原文判定",
                    "reason_type": "无",
                    "correct_conclusion": "测试桩",
                }
                for i in range(1, total + 1)
            ]
        },
        ensure_ascii=False,
    )


def set_quiz_state(day: int, score: float | None, total: int | None, taken: bool) -> None:
    """直接改写副本库里某天的成绩，用于构造前置状态。"""
    db = SessionLocal()
    try:
        row = (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == TEST_USER, AiLearningProgress.day == day)
            .first()
        )
        if row is None:
            row = AiLearningProgress(
                user_id=TEST_USER,
                day=day,
                study_date="",
                mastery_status="待评估",
                learned_points=[],
                pending_route=[],
                weak_points=[],
                source_file="",
            )
            db.add(row)
        row.quiz_score = score
        row.quiz_total = total
        row.quiz_taken = taken
        db.commit()
    finally:
        db.close()


def pass_through(last_passed: int) -> None:
    """把 1..last_passed 标为满分通过，其余 1-25 清掉成绩。

    （原先只清 1-4；该用户后来真实生成了 Day 5 并有成绩，
    不清掉会让「新口径 max_unlocked=0」这类断言被残留数据带偏。）
    """
    for d in range(1, 26):
        if d <= last_passed:
            set_quiz_state(d, 3.0, 3, True)
        else:
            set_quiz_state(d, None, None, False)


def knowledge_review_snapshot(db, day: int) -> list[dict]:
    """该天知识卡的间隔快照。交卷后重新查询，避免身份映射里的旧对象。"""
    db.expire_all()
    chunks = (
        db.query(AiLearningChunk)
        .filter(
            AiLearningChunk.day == day,
            AiLearningChunk.section_type == "knowledge",
            AiLearningChunk.course_slug == "agent-learning",
        )
        .all()
    )
    snaps = []
    for chunk in chunks:
        review = (
            db.query(AiLearningReview)
            .filter(
                AiLearningReview.chunk_id == chunk.id,
                AiLearningReview.user_id == TEST_USER,
            )
            .one_or_none()
        )
        if review is None:
            continue
        snaps.append(
            {
                "id": review.id,
                "interval_days": review.interval_days,
                "due_date": review.due_date,
                "is_weak": bool(review.is_weak),
                "status": review.status,
                "chunk_weak": bool(chunk.is_weak),
            }
        )
    snaps.sort(key=lambda item: item["id"])
    return snaps


def grade_with(db, day: int, judgements: list[str]) -> dict:
    llm_module.llm_service.chat_completion = lambda messages, temperature=0.1, **_kwargs: json.dumps(  # type: ignore[method-assign]
        {
            "items": [
                {
                    "question_index": i,
                    "judgement": judgement,
                    "basis": "b",
                    "reason_type": "无" if judgement == "正确" else "概念混淆",
                    "correct_conclusion": "c",
                }
                for i, judgement in enumerate(judgements, start=1)
            ]
        },
        ensure_ascii=False,
    )
    return ai_learning_service.grade_quiz(
        db,
        user_id=TEST_USER,
        day=day,
        answers=[{"question_index": i, "answer": "A"} for i in range(1, len(judgements) + 1)],
    )


def main() -> int:
    """执行全部断言。"""
    # Source snapshots vary: establish this regression's historical Day 5 and
    # Day 1 review assumptions explicitly in the disposable copy.
    from app.services.ai_learning_generation_validate import normalize_generated_day
    from app.models.ai_learning_generated_day import AiLearningGeneratedDay
    from tests.test_generated_day_validate import good
    with SessionLocal() as fixture:
        repo = AiLearningRepository(fixture)
        if 5 not in repo.list_question_days(TEST_USER):
            payload = normalize_generated_day(good(5), 5)
            row = repo.get_generated_day(TEST_USER, 5)
            if row is None:
                row = AiLearningGeneratedDay(user_id=TEST_USER, day=5)
                fixture.add(row)
            row.status = "pending_review"
            row.content_json, row.quiz = payload["content_json"], payload["quiz"]
            fixture.commit()
            ai_learning_service.approve_generated_day(fixture, TEST_USER, 5)
        ai_learning_service._ensure_day_reviews(fixture, TEST_USER, 1, "agent-learning")
        fixture.commit()
    # 本测试专注状态推进；答案键/混合判分由 test_learning_quality 覆盖。
    ai_learning_service._quiz_rules = lambda *_args: {}
    # 打桩：所有判分一律判「正确」
    llm_module.llm_service.chat_completion = (  # type: ignore[method-assign]
        lambda messages, temperature=0.1, **_kwargs: all_correct_json(3)
    )

    db = SessionLocal()
    try:
        print("--- 1. 用户实际状态：Day 3 已满分通过 → 应指向 Day 4 ---")
        pass_through(3)
        check("当前应练习天", ai_learning_service.get_current_quiz_day(db, TEST_USER), (4, False))

        quiz = ai_learning_service.get_quiz(db, TEST_USER)
        check("取题默认天", quiz["day"], 4)
        check("Day 4 题目数", len(quiz["questions"]), 3)
        check("all_done", quiz["all_done"], False)
        check(
            "题目字段完整",
            all({"index", "content", "options", "has_options"} <= set(q) for q in quiz["questions"]),
            True,
        )
        check("显式指定 day=3 仍可用", ai_learning_service.get_quiz(db, TEST_USER, day=3)["day"], 3)

        print("--- 2. 已作答但未满分（2/3）不算通过 ---")
        set_quiz_state(4, 2.0, 3, True)
        check("当前应练习天仍是 Day 4", ai_learning_service.get_current_quiz_day(db, TEST_USER), (4, False))
        check("取题默认天仍是 Day 4", ai_learning_service.get_quiz(db, TEST_USER)["day"], 4)

        print("--- 3. 无任何通过记录时：从第一天有题目的 Day 开始 ---")
        pass_through(0)
        check("无通过记录回到 Day 1", ai_learning_service.get_current_quiz_day(db, TEST_USER), (1, False))

        print("--- 4. Day 3 满分通过：next_day 应为 4（用户报告的场景）---")
        pass_through(2)
        graded = ai_learning_service.grade_quiz(
            db, user_id=TEST_USER, day=3, answers=[{"question_index": i, "answer": "A"} for i in (1, 2, 3)]
        )
        check("得分", graded["score"], 3.0)
        check("判分题数", graded["judged"], 3)
        check("next_day", graded["next_day"], 4)
        check("通过后当前应练习天", ai_learning_service.get_current_quiz_day(db, TEST_USER), (4, False))
        check("再次取题已到 Day 4", ai_learning_service.get_quiz(db, TEST_USER)["day"], 4)

        print("--- 5. 未满分判分不推进（Day 4 答错一题）---")
        pass_through(3)
        set_quiz_state(4, None, None, False)
        llm_module.llm_service.chat_completion = lambda messages, temperature=0.1, **_kwargs: json.dumps(  # type: ignore[method-assign]
            {
                "items": [
                    {"question_index": 1, "judgement": "正确", "basis": "b", "reason_type": "无", "correct_conclusion": "c"},
                    {"question_index": 2, "judgement": "错误", "basis": "b", "reason_type": "概念混淆", "correct_conclusion": "c"},
                    {"question_index": 3, "judgement": "正确", "basis": "b", "reason_type": "无", "correct_conclusion": "c"},
                ]
            },
            ensure_ascii=False,
        )
        graded = ai_learning_service.grade_quiz(
            db, user_id=TEST_USER, day=4, answers=[{"question_index": i, "answer": "A"} for i in (1, 2, 3)]
        )
        check("得分", graded["score"], 2.0)
        check("未满分 next_day", graded["next_day"], None)
        check("仍停留在 Day 4", ai_learning_service.get_quiz(db, TEST_USER)["day"], 4)
        expected_review = (date.today() + timedelta(days=1)).isoformat()
        wrong_row = (
            db.query(WrongQuestion)
            .filter(
                WrongQuestion.user_id == TEST_USER,
                WrongQuestion.module == "大模型学习",
            )
            .order_by(WrongQuestion.id.desc())
            .first()
        )
        check(
            "公开课错题复习日为本地明天",
            None if wrong_row is None else wrong_row.next_review_date,
            expected_review,
        )

        print("--- 6. Day 4 满分通过：Day 5 已有（用户生成的）题目 → next_day=5 ---")
        # 数据口径更新（CHG-030）：该用户已真实生成并生效 Day 5 内容，
        # 「Day 5 无题目 → all_done」的前提不再成立；all_done 场景顺延到 Day 6 验证。
        pass_through(3)
        set_quiz_state(4, None, None, False)
        llm_module.llm_service.chat_completion = lambda messages, temperature=0.1, **_kwargs: all_correct_json(3)  # type: ignore[method-assign]
        graded = ai_learning_service.grade_quiz(
            db, user_id=TEST_USER, day=4, answers=[{"question_index": i, "answer": "A"} for i in (1, 2, 3)]
        )
        check("得分", graded["score"], 3.0)
        check("下一日 next_day=5", graded["next_day"], 5)
        check("当前应练习推进到 Day 5", ai_learning_service.get_current_quiz_day(db, TEST_USER), (5, False))
        check("取题未 all_done", ai_learning_service.get_quiz(db, TEST_USER)["all_done"], False)

        print("--- 6b. 最后有题目的一天满分通过 → all_done ---")
        question_days = AiLearningRepository(db).list_question_days(TEST_USER)
        last_with_quiz = max(question_days)
        pass_through(last_with_quiz - 1)
        set_quiz_state(last_with_quiz, None, None, False)
        graded = ai_learning_service.grade_quiz(
            db,
            user_id=TEST_USER,
            day=last_with_quiz,
            answers=[{"question_index": i, "answer": "A"} for i in (1, 2, 3)],
        )
        check("得分", graded["score"], 3.0)
        check("无下一日 next_day", graded["next_day"], None)
        check(
            "当前天停在最后有题的天",
            ai_learning_service.get_current_quiz_day(db, TEST_USER),
            (last_with_quiz, True),
        )
        check("取题带 all_done", ai_learning_service.get_quiz(db, TEST_USER)["all_done"], True)

        print("--- 7. 锁定天不可取题 / 不可判分 / 进度口径认小测 ---")
        pass_through(0)
        summary = ai_learning_service.get_progress_summary(db, TEST_USER)
        check("新口径 max_unlocked=0", summary["max_unlocked_day"], 0)
        check("新口径 current_day=1", summary["current_day"], 1)
        try:
            ai_learning_service.get_lesson(db, TEST_USER, day=2)
            check("锁定天 get_lesson 应抛错", False, True)
        except DayLockedError as exc:
            check("锁定天 get_lesson 抛 DayLockedError", exc.day, 2)
        try:
            ai_learning_service.get_quiz(db, TEST_USER, day=10)
            check("锁定天 get_quiz 应抛错", False, True)
        except DayLockedError as exc:
            check("锁定天 get_quiz 抛 DayLockedError", exc.day, 10)
        try:
            ai_learning_service.grade_quiz(
                db, user_id=TEST_USER, day=10, answers=[{"question_index": 1, "answer": "A"}]
            )
            check("锁定天 grade_quiz 应抛错", False, True)
        except DayLockedError as exc:
            check("锁定天 grade_quiz 抛 DayLockedError", exc.day, 10)

        print("--- 8. 未满分不改知识卡间隔；满分才前进一格 ---")
        pass_through(0)
        before = knowledge_review_snapshot(db, 1)
        check("Day 1 知识卡有复习行", len(before) > 0, True)
        graded = grade_with(db, 1, ["正确", "错误", "正确"])
        check("2/3 下一步是留在今天", "留在今天" in graded["next_action"], True)
        check("2/3 不承诺重讲", "重讲" in graded["next_action"] or "穿插" in graded["next_action"], False)
        mid = knowledge_review_snapshot(db, 1)
        check("2/3 后间隔到期薄弱与状态不变", mid, before)
        graded = grade_with(db, 1, ["错误", "错误", "正确"])
        check("1/3 下一步是留在今天", "留在今天" in graded["next_action"], True)
        low = knowledge_review_snapshot(db, 1)
        check("1/3 后间隔到期薄弱与状态不变", low, before)
        graded = grade_with(db, 1, ["正确", "正确", "正确"])
        check("满分下一步可以进入下一天", "可以进入下一天" in graded["next_action"], True)
        passed = {item["id"]: item for item in knowledge_review_snapshot(db, 1)}
        advanced = True
        for item in before:
            nxt = passed[item["id"]]
            idx = REVIEW_INTERVALS.index(item["interval_days"]) if item["interval_days"] in REVIEW_INTERVALS else 0
            expect_interval = REVIEW_INTERVALS[min(idx + 1, len(REVIEW_INTERVALS) - 1)]
            if item["chunk_weak"]:
                expect_interval = min(expect_interval, WEAK_INTERVAL_CAP)
            expect_due = (date.today() + timedelta(days=expect_interval)).isoformat()
            if not (
                nxt["interval_days"] == expect_interval
                and nxt["due_date"] == expect_due
                and nxt["is_weak"] is item["chunk_weak"]
                and nxt["status"] == "pending"
            ):
                advanced = False
                print(f"      间隔未按满分前进: {item} -> {nxt} 期望间隔 {expect_interval}")
        check("3/3 后间隔前进且只保留课程卡薄弱标记", advanced, True)
    finally:
        db.close()


    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
