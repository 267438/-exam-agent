"""
自建课答对题召回回归测试（CHG-049）。

在临时空库上运行，绝不触碰 backend/exam_agent.db。
LLM 被打桩，无需 API Key。

覆盖：
    1. 答对 1 题 → 1 行，到期本地 +7；答错的题没有 recall 行，错题复习日仍是明天
    2. 当天再次答对同一题，到期日不变
    3. 曾答对后又答错，该行变为 done
    4. 已过期的 pending 行再次答对后，到期重置为本地 +7
    5. 重生成该天讲义后行数为 0；按审查意见修订后同样为 0
    6. 还记得两次后间隔为 30，第三次 done；没记住则到期为明天，再还记得重置为 7
    7. 他人的行 404；召回落库失败不推翻判分；删除课程后行数为 0

运行：
    cd backend && python tests/test_custom_course_recall.py
"""

from __future__ import annotations

import os
import re
import sys
from datetime import date, timedelta

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from tests.business_fixture import configure_database, prepare_database
configure_database()

from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.custom_course_recall import CustomCourseRecall  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.repositories.custom_course_repository import CustomCourseRepository  # noqa: E402
from app.schemas.custom_course_schema import CourseCreateRequest  # noqa: E402
from app.services import custom_course_llm  # noqa: E402
from app.services.custom_course_errors import CustomCourseError  # noqa: E402
from app.services.custom_course_service import custom_course_service  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER = "recall_user"
OTHER = "recall_other"
TOTAL_DAYS = 3

FAILURES: list[str] = []


def check(label: str, actual, expected) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def outline_payload() -> dict:
    return {
        "title": "召回测试课",
        "total_days": TOTAL_DAYS,
        "days": [
            {
                "day": i,
                "title": f"Day {i} 主题",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, TOTAL_DAYS + 1)
        ],
        "assumptions": ["内容由模型生成，可能有错"],
        "follow_up_question": "",
    }


def lesson_payload(day: int) -> dict:
    return {
        "lesson_markdown": (
            f"## 今日目标\n\n完成 Day {day} 目标。\n\n"
            f"## 知识点一：基础\n\nDay {day} 的知识内容。\n\n"
            f"## 动手练习\n\n写一段代码。"
        ),
        "knowledge_points": [f"要点 {day}"],
        "quiz": [
            {
                "question": f"Day {day} 第 {i} 题",
                "options": [{"key": k, "text": f"{k} 选项"} for k in ("A", "B", "C", "D")],
                "answer": ans,
                "explanation": f"因为 {ans}",
            }
            for i, ans in enumerate(("A", "B", "C"), start=1)
        ],
        "quiz_spares": [
            {
                "question": f"备用 Day {day} 第 {i} 题",
                "options": [{"key": k, "text": f"{k} 选项"} for k in ("A", "B", "C", "D")],
                "answer": ans,
                "explanation": f"因为 {ans}",
            }
            for i, ans in enumerate(("A", "B", "C"), start=1)
        ],
    }


def fake_complete_json(system_prompt, user_prompt, temperature=0.3, retries=1):
    if "课程讲师" in system_prompt:
        matched = re.search(r"第 (\d+) 天", user_prompt)
        return lesson_payload(int(matched.group(1)) if matched else 1)
    return outline_payload()


def answers(correct_count: int) -> list[dict]:
    given = ["A", "B", "C"]
    return [
        {
            "question_index": i,
            "answer": given[i - 1] if i <= correct_count else "D",
        }
        for i in range(1, 4)
    ]


def recall_rows(db, course_id: int) -> list[CustomCourseRecall]:
    return (
        db.query(CustomCourseRecall)
        .filter(
            CustomCourseRecall.user_id == USER,
            CustomCourseRecall.course_id == course_id,
        )
        .order_by(CustomCourseRecall.question_index)
        .all()
    )


def main() -> int:
    prepare_database(engine)
    db = SessionLocal()
    today = date.today().isoformat()
    plus7 = (date.today() + timedelta(days=7)).isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    try:
        for uid in (USER, OTHER):
            db.add(
                User(
                    id=uid,
                    display_name=uid,
                    password_hash=hash_password("Test12345"),
                    is_active=True,
                )
            )
        db.commit()
        custom_course_llm.complete_json = fake_complete_json  # type: ignore[assignment]

        course = custom_course_service.create_course(
            db, USER, CourseCreateRequest(topic="召回主题", target_days=TOTAL_DAYS)
        )
        course_id = course.id
        custom_course_service.confirm(db, USER, course_id)
        custom_course_service.get_or_create_lesson(db, USER, course_id, 1)

        result = custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        check("答对 1 题仍返回判分", result["score"], 1)
        rows = recall_rows(db, course_id)
        check("答对 1 题只建 1 行", len(rows), 1)
        check("到期日为本地 +7", rows[0].due_date, plus7)
        check("初始间隔 7", rows[0].interval_days, 7)
        check("状态 pending", rows[0].status, "pending")
        check("快照题干", rows[0].question, "Day 1 第 1 题")
        check("快照正确答案", rows[0].answer, "A")
        check("题号", rows[0].question_index, 1)
        wrong_rows = (
            db.query(WrongQuestion)
            .filter(WrongQuestion.user_id == USER, WrongQuestion.module == "自定义课程")
            .all()
        )
        check("答错仍写 2 条错题", len(wrong_rows), 2)
        check(
            "错题复习日仍是本地明天",
            sorted(row.next_review_date for row in wrong_rows),
            [tomorrow, tomorrow],
        )
        listed = custom_course_service.list_due_recalls(db, USER, today)
        check("未到期不进待办汇总", listed["courses"], [])

        due_before = rows[0].due_date
        custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        db.expire_all()
        rows = recall_rows(db, course_id)
        check("再次答对仍是 1 行", len(rows), 1)
        check("未到期再次答对不后推", rows[0].due_date, due_before)

        custom_course_service.submit_quiz(db, USER, course_id, 1, answers(0))
        db.expire_all()
        rows = recall_rows(db, course_id)
        check("答错后仍只有原行", len(rows), 1)
        check("曾答对后又答错变为 done", rows[0].status, "done")

        rows[0].status = "pending"
        rows[0].due_date = today
        db.commit()
        before_count = len(recall_rows(db, course_id))
        view = custom_course_service.list_course_recalls(db, USER, course_id)
        db.expire_all()
        rows = recall_rows(db, course_id)
        check("到期列表有 1 题", len(view["items"]), 1)
        check("列表带出快照答案", view["items"][0]["answer"], "A")
        check("只读列表不改到期日", rows[0].due_date, today)
        check("只读列表不改行数", len(rows), before_count)

        custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        db.expire_all()
        rows = recall_rows(db, course_id)
        check("过期后再答对重置为 +7", rows[0].due_date, plus7)
        check("过期后再答对间隔回到 7", rows[0].interval_days, 7)
        check("过期后再答对重新 pending", rows[0].status, "pending")

        custom_course_service.regenerate_lesson(db, USER, course_id, 1)
        db.expire_all()
        check("重生成后行数为 0", len(recall_rows(db, course_id)), 0)

        custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        lesson = CustomCourseRepository(db).get_lesson(USER, course_id, 1)
        assert lesson is not None
        lesson.ai_review = {
            "issues": [{"target": "quiz", "problem": "题干含糊", "suggestion": "写清楚"}]
        }
        CustomCourseRepository(db).save_lesson(lesson)
        custom_course_service.revise_lesson(db, USER, course_id, 1)
        db.expire_all()
        check("修订讲义后行数为 0", len(recall_rows(db, course_id)), 0)

        custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        db.expire_all()
        row = recall_rows(db, course_id)[0]
        try:
            custom_course_service.complete_recall(db, OTHER, course_id, row.id, True)
            check("他人记一笔应 404", False, True)
        except CustomCourseError as exc:
            check("他人记一笔 404", exc.status_code, 404)

        row = db.merge(row)
        row.due_date = today
        db.commit()
        first = custom_course_service.complete_recall(db, USER, course_id, row.id, True)
        check("还记得一次间隔 15", first["interval_days"], 15)
        check("还记得一次仍 pending", first["status"], "pending")
        row = db.merge(row)
        row.due_date = today
        db.commit()
        second = custom_course_service.complete_recall(db, USER, course_id, row.id, True)
        check("还记得两次间隔 30", second["interval_days"], 30)
        check("还记得两次仍 pending", second["status"], "pending")
        graduated_due = today
        row = db.merge(row)
        row.due_date = today
        db.commit()
        third = custom_course_service.complete_recall(db, USER, course_id, row.id, True)
        check("第三次还记得 done", third["status"], "done")
        check("毕业不再改到期日", third["due_date"], graduated_due)
        try:
            custom_course_service.complete_recall(db, USER, course_id, row.id, True)
            check("已毕业再记应 404", False, True)
        except CustomCourseError as exc:
            check("已毕业再记 404", exc.status_code, 404)

        custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        db.expire_all()
        row = recall_rows(db, course_id)[0]
        row = db.merge(row)
        row.due_date = today
        db.commit()
        forgotten = custom_course_service.complete_recall(db, USER, course_id, row.id, False)
        check("没记住间隔为 1", forgotten["interval_days"], 1)
        check("没记住到期为明天", forgotten["due_date"], tomorrow)
        check("没记住仍 pending", forgotten["status"], "pending")
        row = db.merge(row)
        row.due_date = today
        db.commit()
        remembered_again = custom_course_service.complete_recall(
            db, USER, course_id, row.id, True
        )
        check("没记住后再还记得重置为 7", remembered_again["interval_days"], 7)
        check("重置后到期为 +7", remembered_again["due_date"], plus7)

        original = CustomCourseRepository.apply_quiz_recalls

        def explode(self, *args, **kwargs):  # noqa: ANN001
            raise RuntimeError("recall down")

        CustomCourseRepository.apply_quiz_recalls = explode  # type: ignore[method-assign]
        try:
            due_snapshot = [
                (item.question_index, item.due_date, item.status)
                for item in recall_rows(db, course_id)
            ]
            graded = custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
            check("召回落库失败仍返回分数", graded["score"], 1)
            db.expire_all()
            after_fail = [
                (item.question_index, item.due_date, item.status)
                for item in recall_rows(db, course_id)
            ]
            check("召回落库失败不改已有行", after_fail, due_snapshot)
        finally:
            CustomCourseRepository.apply_quiz_recalls = original  # type: ignore[method-assign]

        custom_course_service.delete_course(db, USER, course_id)
        left = db.query(CustomCourseRecall).filter(CustomCourseRecall.course_id == course_id).count()
        check("删除课程后行数为 0", left, 0)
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
