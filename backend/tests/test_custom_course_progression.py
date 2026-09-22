"""
自定义课程「按天生成 + 2/3 门控」回归测试。

在**临时空库**上运行，绝不触碰 backend/exam_agent.db。
LLM 调用被 monkeypatch 成固定输出，无需 API Key、结果确定。

覆盖（计划任务 15）：
    1. create → draft；列表可见
    2. confirm → active；current_day=1、max_unlocked_day=0
    3. 未通过 Day1 时 GET Day2 讲义 → 404 且不落行
    4. GET Day1 讲义 → ready 且 quiz 无 answer
    5. submit 1/3 → 未通过、仍在 Day1；错题本写入 2 条（module=自定义课程）
    6. submit 2/3 → 通过、current_day=2
    7. 并发 GET Day2 讲义成功（模拟前端双发，不得 UNIQUE 500）
    8. 再 GET Day1 不二次调用 LLM
    9. Day2、Day3 均 2/3 → completed、current_day=3
    10. completed 后再交全错：passed=False 但 status 仍 completed
    11. upsert_progress 撞 ``(user_id, course_id, day)`` 唯一键时回滚重读，不 500

运行：
    cd backend && python tests/test_custom_course_progression.py
"""

from __future__ import annotations

import os
from datetime import date, timedelta
import re
import sys
import tempfile
import threading

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

_TMP = tempfile.mkdtemp(prefix="custom_course_prog_")
_DB = os.path.join(_TMP, "t.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "custom-course-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.custom_course import CustomCourseLesson  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.repositories.custom_course_repository import CustomCourseRepository  # noqa: E402
from app.schemas.custom_course_schema import CourseCreateRequest  # noqa: E402
from app.services import custom_course_llm  # noqa: E402
from app.services.custom_course_errors import CustomCourseError  # noqa: E402
from app.services.custom_course_service import custom_course_service  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER = "prog_user"
TOTAL_DAYS = 3

FAILURES: list[str] = []
CALLS = {"outline": 0, "lesson": 0}


def check(label: str, actual, expected) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def outline_payload() -> dict:
    return {
        "title": "测试课程",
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
                "options": [
                    {"key": k, "text": f"{k} 选项"} for k in ("A", "B", "C", "D")
                ],
                "answer": ans,
                "explanation": f"因为 {ans}",
            }
            for i, ans in enumerate(("A", "B", "C"), start=1)
        ],
    }


def fake_complete_json(system_prompt, user_prompt, temperature=0.3, retries=1):
    """按 prompt 类型返回大纲或讲义；讲义按 user_prompt 里的天数变化。"""
    if "课程讲师" in system_prompt:
        CALLS["lesson"] += 1
        m = re.search(r"第 (\d+) 天", user_prompt)
        return lesson_payload(int(m.group(1)) if m else 1)
    CALLS["outline"] += 1
    return outline_payload()


def answers(correct_count: int) -> list[dict]:
    """构造恰好答对 correct_count 题的作答（正确顺序为 A/B/C）。"""
    given = ["A", "B", "C"]
    out = []
    for i in range(1, 4):
        out.append(
            {
                "question_index": i,
                "answer": given[i - 1] if i <= correct_count else "D",
            }
        )
    return out


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.add(
            User(
                id=USER,
                display_name=USER,
                password_hash=hash_password("Test12345"),
                is_active=True,
            )
        )
        db.commit()

        custom_course_llm.complete_json = fake_complete_json  # type: ignore[assignment]

        # 1. create → draft；列表可见
        payload = CourseCreateRequest(topic="测试主题", target_days=TOTAL_DAYS)
        course = custom_course_service.create_course(db, USER, payload)
        course_id = course.id
        check("create status=draft", course.status, "draft")
        listing = custom_course_service.list_courses(db, USER)
        check("列表可见", [c["id"] for c in listing], [course_id])

        # 2. confirm → active；current_day=1、max_unlocked_day=0
        detail = custom_course_service.get_detail(db, USER, course_id)
        check("draft current_day=1", detail["current_day"], 1)
        custom_course_service.confirm(db, USER, course_id)
        detail = custom_course_service.get_detail(db, USER, course_id)
        check("confirm status=active", detail["status"], "active")
        check("confirm current_day=1", detail["current_day"], 1)
        check("confirm max_unlocked_day=0", detail["max_unlocked_day"], 0)

        # 3. 未通过 Day1 时 GET Day2 → 404 且不落行
        try:
            custom_course_service.get_or_create_lesson(db, USER, course_id, 2)
            check("锁定天 GET 抛异常", False, True)
        except CustomCourseError as e:
            check("锁定天 GET 404", e.status_code, 404)
        check(
            "锁定天无 lesson 行",
            CustomCourseRepository(db).get_lesson(USER, course_id, 2),
            None,
        )

        # 4. GET Day1 → ready 且 quiz 无 answer
        lesson = custom_course_service.get_or_create_lesson(db, USER, course_id, 1)
        check("Day1 讲义 ready", lesson["status"], "ready")
        check(
            "Day1 quiz 无 answer",
            all("answer" not in q and "explanation" not in q for q in lesson["quiz"]),
            True,
        )
        check("Day1 quiz 题数", len(lesson["quiz"]), 3)
        day1_markdown = lesson["lesson_markdown"]

        # 5. submit 1/3 → 未通过、仍在 Day1
        r = custom_course_service.submit_quiz(db, USER, course_id, 1, answers(1))
        check("1/3 passed", r["passed"], False)
        check("1/3 current_day", r["current_day"], 1)
        wrong_after_fail = (
            db.query(WrongQuestion)
            .filter(
                WrongQuestion.user_id == USER,
                WrongQuestion.module == "自定义课程",
            )
            .count()
        )
        check("1/3 写入 2 条错题", wrong_after_fail, 2)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        wrong_rows = (
            db.query(WrongQuestion)
            .filter(
                WrongQuestion.user_id == USER,
                WrongQuestion.module == "自定义课程",
            )
            .all()
        )
        check(
            "错题复习日为本地明天",
            sorted(r.next_review_date for r in wrong_rows),
            [tomorrow, tomorrow],
        )

        # 6. submit 2/3 → 通过、current_day=2
        r = custom_course_service.submit_quiz(db, USER, course_id, 1, answers(2))
        check("2/3 passed", r["passed"], True)
        check("2/3 current_day", r["current_day"], 2)

        # 7. 并发 GET Day2：模拟前端 Strict Mode / 409 轮询双发，不得 500
        boxes: list = [None, None]
        barrier = threading.Barrier(2)

        def _worker(i: int) -> None:
            dbn = SessionLocal()
            try:
                barrier.wait(timeout=5)
                boxes[i] = custom_course_service.get_or_create_lesson(
                    dbn, USER, course_id, 2
                )
            except Exception as e:  # noqa: BLE001
                boxes[i] = e
            finally:
                dbn.close()

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)

        unique_hits = [
            r for r in boxes if isinstance(r, BaseException) and "UNIQUE constraint" in str(r)
        ]
        check("并发 GET Day2 无 UNIQUE 500", unique_hits, [])
        other_err = [
            r
            for r in boxes
            if isinstance(r, Exception)
            and "UNIQUE constraint" not in str(r)
            and not (
                isinstance(r, CustomCourseError) and r.code == "generating"
            )
        ]
        check("并发 GET Day2 无其它异常", other_err, [])
        successes = [r for r in boxes if isinstance(r, dict)]
        check("并发 GET Day2 至少一次成功", len(successes) >= 1, True)
        if successes:
            check("Day2 讲义 ready", successes[0]["status"], "ready")
        else:
            # 两边都 409 时补一次串行 GET，避免后续步骤缺讲义行
            lesson2 = custom_course_service.get_or_create_lesson(db, USER, course_id, 2)
            check("Day2 讲义 ready", lesson2["status"], "ready")

        # 8. 再 GET Day1 不二次调用 LLM
        before = CALLS["lesson"]
        lesson_again = custom_course_service.get_or_create_lesson(db, USER, course_id, 1)
        check("Day1 复用同一讲义", lesson_again["lesson_markdown"], day1_markdown)
        check("Day1 未二次调用 LLM", CALLS["lesson"], before)

        # 9. Day2、Day3 均 2/3 → completed、current_day=3
        custom_course_service.submit_quiz(db, USER, course_id, 2, answers(2))
        custom_course_service.get_or_create_lesson(db, USER, course_id, 3)
        r = custom_course_service.submit_quiz(db, USER, course_id, 3, answers(2))
        check("Day3 通过", r["passed"], True)
        detail = custom_course_service.get_detail(db, USER, course_id)
        check("全部通过 status=completed", detail["status"], "completed")
        check("全部通过 current_day=3", detail["current_day"], TOTAL_DAYS)

        # 10. completed 后再交全错：passed=False 但 status 仍 completed
        r = custom_course_service.submit_quiz(db, USER, course_id, 3, answers(0))
        check("重测全错 passed=False", r["passed"], False)
        detail = custom_course_service.get_detail(db, USER, course_id)
        check("重测后 status 仍 completed", detail["status"], "completed")
        check("重测后 max_unlocked=3", detail["max_unlocked_day"], TOTAL_DAYS)

        # 11. upsert 先读后写的竞态：get_progress_day 假装看不到已有行，
        # 迫使走 INSERT，必须吞掉 UNIQUE 并落到更新分支（CHG-028）。
        db.expire_all()
        orig_get = CustomCourseRepository.get_progress_day
        remaining = {"n": 1}

        def once_none(self, user_id, course_id, day):
            if remaining["n"] > 0:
                remaining["n"] -= 1
                return None
            return orig_get(self, user_id, course_id, day)

        CustomCourseRepository.get_progress_day = once_none  # type: ignore[method-assign]
        try:
            CustomCourseRepository(db).upsert_progress(
                {
                    "user_id": USER,
                    "course_id": course_id,
                    "day": 2,
                    "quiz_score": None,
                    "quiz_total": 3,
                    "quiz_taken": False,
                    "passed": False,
                    "answers": [],
                    "studied_at": None,
                }
            )
            row = orig_get(CustomCourseRepository(db), USER, course_id, 2)
            check("撞唯一键后进度行仍在", row is not None, True)
            day2_count = len(
                [
                    r
                    for r in CustomCourseRepository(db).list_progress(USER, course_id)
                    if r.day == 2
                ]
            )
            check("撞唯一键后 Day2 仍一行", day2_count, 1)
        except Exception as e:  # noqa: BLE001
            check("撞唯一键后不抛异常", type(e).__name__, "无异常")
        finally:
            CustomCourseRepository.get_progress_day = orig_get  # type: ignore[method-assign]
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
