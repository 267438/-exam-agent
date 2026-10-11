"""
进程启动时收口孤儿 generating 行（CHG-042）。

覆盖：大纲 generating（无旧稿 → failed / 有旧稿 → draft）、讲义 generating → failed、
按需生成 Day generating → failed 且清空正文、ready/draft 不动、二次调用幂等。

在临时空库上运行，不触碰 backend/exam_agent.db。

运行：
    cd backend && python tests/test_generation_orphan.py
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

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
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_GENERATING as DAY_GENERATING,
    AiLearningGeneratedDay,
)
from app.models.custom_course import CustomCourse, CustomCourseLesson  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.generation_orphan import ORPHAN_MESSAGE, fail_orphaned_generations  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER = "orphan_user"
FAILURES: list[str] = []


def check(label: str, actual, expected) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def outline_payload() -> dict:
    return {
        "title": "旧大纲",
        "total_days": 2,
        "days": [
            {"day": 1, "title": "Day 1", "objectives": ["a"], "estimated_minutes": 45},
            {"day": 2, "title": "Day 2", "objectives": ["b"], "estimated_minutes": 45},
        ],
        "assumptions": [],
        "follow_up_question": "",
    }


def main() -> int:
    prepare_database(engine)
    db = SessionLocal()
    try:
        db.add(User(id=USER, display_name=USER, password_hash=hash_password("Test12345")))
        started = datetime.utcnow()

        first = CustomCourse(
            user_id=USER,
            topic="首次生成",
            status="generating",
            generation_version=3, execution_token="claimed",
            outline={},
            generating_started_at=started,
        )
        restart = CustomCourse(
            user_id=USER,
            topic="重生成大纲",
            status="generating",
            generation_version=3, execution_token="claimed",
            outline=outline_payload(),
            generating_started_at=started,
        )
        draft = CustomCourse(
            user_id=USER,
            topic="草稿不动",
            status="draft",
            outline=outline_payload(),
        )
        db.add_all([first, restart, draft])
        db.flush()

        active = CustomCourse(
            user_id=USER,
            topic="进行中课程",
            status="active",
            outline=outline_payload(),
        )
        db.add(active)
        db.flush()

        gen_lesson = CustomCourseLesson(
            course_id=active.id,
            user_id=USER,
            day=1,
            status="generating",
            generation_version=3, execution_token="claimed",
            generating_started_at=started,
            lesson_markdown="",
        )
        ready_lesson = CustomCourseLesson(
            course_id=active.id,
            user_id=USER,
            day=2,
            status="ready",
            generation_version=3, execution_token="revision",
            lesson_markdown="旧正文",
            knowledge_points=["要点"],
        )
        db.add_all([gen_lesson, ready_lesson])

        gen_day = AiLearningGeneratedDay(
            user_id=USER,
            day=5,
            status=DAY_GENERATING,
            generation_version=3, execution_token="claimed",
            topic="RAG",
            content_json={"knowledge": [{"title": "应被清空"}]},
            quiz=[{"question": "旧题"}],
            generating_started_at=started,
        )
        db.add(gen_day)
        db.commit()

        stats = fail_orphaned_generations(db)
        check("大纲孤儿条数", stats["outline"], 2)
        check("讲义孤儿条数", stats["lesson"], 2)
        check("Day 孤儿条数", stats["day"], 1)

        db.expire_all()
        first_row = db.query(CustomCourse).filter(CustomCourse.id == first.id).one()
        restart_row = db.query(CustomCourse).filter(CustomCourse.id == restart.id).one()
        draft_row = db.query(CustomCourse).filter(CustomCourse.id == draft.id).one()
        check("无旧稿大纲 → failed", first_row.status, "failed")
        check("无旧稿失败文案", first_row.error_message, ORPHAN_MESSAGE)
        check("有旧稿大纲 → draft", restart_row.status, "draft")
        check("旧大纲保留", restart_row.outline.get("title"), "旧大纲")
        check("草稿课程不动", draft_row.status, "draft")

        gen_l = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == gen_lesson.id).one()
        ready_l = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == ready_lesson.id).one()
        check("讲义孤儿 → failed", gen_l.status, "failed")
        check("讲义失败文案", gen_l.error_message, ORPHAN_MESSAGE)
        check("讲义 generating_started_at 清空", gen_l.generating_started_at, None)
        check("ready 讲义不动", ready_l.status, "ready")
        check("ready 讲义正文不动", ready_l.lesson_markdown, "旧正文")
        check("ready 修订执行权已释放", ready_l.execution_token, None)
        check("ready 修订旧结果失效", ready_l.generation_version, 4)
        check("讲义失败执行权已释放", gen_l.execution_token, None)
        check("大纲失败执行权已释放", first_row.execution_token, None)
        check("大纲旧结果失效", first_row.generation_version, 4)

        day_row = (
            db.query(AiLearningGeneratedDay)
            .filter(AiLearningGeneratedDay.user_id == USER, AiLearningGeneratedDay.day == 5)
            .one()
        )
        check("Day 孤儿 → failed", day_row.status, "failed")
        check("Day 失败文案", day_row.error_message, ORPHAN_MESSAGE)
        check("Day 正文已清空", day_row.content_json, {})
        check("Day 小测已清空", day_row.quiz, [])

        again = fail_orphaned_generations(db)
        check("二次调用大纲 0", again["outline"], 0)
        check("二次调用讲义 0", again["lesson"], 0)
        check("二次调用 Day 0", again["day"], 0)
    finally:
        db.close()

    print()
    if FAILURES:
        print(f"失败 {len(FAILURES)} 项：")
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
