"""
生成等待异步化回归（CHG-035）。

覆盖：
1. create_course(run_llm=False) 立刻落 generating，不调 LLM
2. fill_outline 成功 → draft
3. GET 讲义只读：确认后无行 → 404 not_generated，不调 LLM
4. start_lesson_generation 只占位，complete_claimed_lesson 才调 LLM
5. 自定义课 GENERATING_TIMEOUT_SECONDS > 240（与平台课对齐）

在临时空库上运行，LLM 打桩。

运行：
    cd backend && python tests/test_async_generation.py
"""

from __future__ import annotations

import os
import re
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

_TMP = tempfile.mkdtemp(prefix="async_gen_")
_DB = os.path.join(_TMP, "t.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "async-gen-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.user import User  # noqa: E402
from app.schemas.custom_course_schema import CourseCreateRequest  # noqa: E402
from app.services import custom_course_llm  # noqa: E402
from app.services.custom_course_constants import GENERATING_TIMEOUT_SECONDS  # noqa: E402
from app.services.custom_course_errors import CustomCourseError  # noqa: E402
from app.services.custom_course_service import custom_course_service  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER = "async_user"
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
        "title": "异步课",
        "total_days": TOTAL_DAYS,
        "days": [
            {
                "day": i,
                "title": f"Day {i}",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, TOTAL_DAYS + 1)
        ],
        "assumptions": [],
        "follow_up_question": "",
    }


def lesson_payload(day: int) -> dict:
    return {
        "lesson_markdown": (
            f"## 今日目标\n\n完成 Day {day}。\n\n"
            f"## 知识点一：基础\n\n内容。\n\n"
            f"## 动手练习\n\n练习。"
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
        CALLS["lesson"] += 1
        m = re.search(r"第 (\d+) 天", user_prompt)
        return lesson_payload(int(m.group(1)) if m else 1)
    CALLS["outline"] += 1
    return outline_payload()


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

        check("自定义课接管阈值 > 240s", GENERATING_TIMEOUT_SECONDS > 240, True)

        payload = CourseCreateRequest(topic="异步主题", target_days=TOTAL_DAYS)
        course = custom_course_service.create_course(db, USER, payload, run_llm=False)
        check("占位 status=generating", course.status, "generating")
        check("占位不调 LLM", CALLS["outline"], 0)
        check("占位大纲为空", bool((course.outline or {}).get("days")), False)

        filled = custom_course_service.fill_outline(db, USER, course.id)
        check("fill 后 status=draft", filled.status, "draft")
        check("fill 调了 1 次大纲 LLM", CALLS["outline"], 1)
        check("fill 后有天数", filled.outline.get("total_days"), TOTAL_DAYS)

        custom_course_service.confirm(db, USER, course.id)

        try:
            custom_course_service.get_lesson(db, USER, course.id, 1)
            check("无讲义行 GET 抛错", False, True)
        except CustomCourseError as e:
            check("无讲义行 404", e.status_code, 404)
            check("无讲义行 code=not_generated", e.code, "not_generated")
        check("GET 讲义不调 LLM", CALLS["lesson"], 0)

        started = custom_course_service.start_lesson_generation(db, USER, course.id, 1)
        check("占位讲义 generating", started["status"], "generating")
        check("占位讲义不调 LLM", CALLS["lesson"], 0)

        try:
            custom_course_service.get_lesson(db, USER, course.id, 1)
            check("generating GET 抛错", False, True)
        except CustomCourseError as e:
            check("generating GET 409", e.status_code, 409)
            check("generating GET code", e.code, "generating")

        done = custom_course_service.complete_claimed_lesson(db, USER, course.id, 1)
        check("后台完成后 ready", done["status"] if done else None, "ready")
        check("后台完成后调 1 次讲义 LLM", CALLS["lesson"], 1)

        again = custom_course_service.get_lesson(db, USER, course.id, 1)
        check("只读 GET ready", again["status"], "ready")
        check("只读 GET 不再调 LLM", CALLS["lesson"], 1)
        check(
            "quiz 无答案",
            all("answer" not in q for q in again["quiz"]),
            True,
        )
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
