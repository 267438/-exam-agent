"""公开课 catalog 与 course_slug 隔离回归（CHG-046）。

在临时空库上运行：
    cd backend && python tests/test_public_course_slug.py
"""

from __future__ import annotations

import os
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

_TMP = tempfile.mkdtemp(prefix="public_course_slug_")
_DB = os.path.join(_TMP, "t.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "public-course-test-secret")

import app.models  # noqa: E402,F401
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.models.ai_learning import (  # noqa: E402
    PUBLIC_OWNER,
    AiLearningChunk,
    AiLearningProgress,
)
from app.models.user import User  # noqa: E402
from app.repositories.ai_learning_repository import AiLearningRepository  # noqa: E402
from app.services.ai_learning_parser import parse_markdown  # noqa: E402
from app.services.ai_learning_service import ai_learning_service  # noqa: E402
from app.services.public_course_catalog import get_course, list_courses  # noqa: E402
from app.services.security import hash_password  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: object = "") -> None:
    if condition:
        print(f"  [PASS] {name}")
    else:
        print(f"  [FAIL] {name} {detail}")
        FAILURES.append(name)


def test_catalog() -> None:
    courses = {c.slug: c for c in list_courses()}
    check("含 agent-learning", "agent-learning" in courses)
    check("含 java-basics", "java-basics" in courses)
    java = get_course("java-basics")
    check("java 12 天", java.total_days == 12, java.total_days)
    check("java 不允许生成", java.allow_generated_days is False)
    check("java 上限 12", java.unlock_ceiling() == 12, java.unlock_ceiling())
    agent = get_course("agent-learning")
    check("agent 允许生成", agent.allow_generated_days is True)
    check("agent 上限 25", agent.unlock_ceiling() == 25, agent.unlock_ceiling())


def test_java_heading() -> None:
    doc = parse_markdown(
        "# Java 基础学习 — 第 1 天\n\n### 知识点 1：JDK\n\n#### 概念解释\n\n正文。\n",
        "day-01.md",
        title_pattern=r"Java\s*基础学习",
        allow_coach_log=False,
    )
    check("java 标题解析出 Day 1", doc.day == 1, doc.day)


def test_dual_course_isolation() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.add(
            User(
                id="slug_a",
                password_hash=hash_password("x"),
            )
        )
        db.add(
            AiLearningChunk(
                owner_user_id=PUBLIC_OWNER,
                origin="course",
                course_slug="agent-learning",
                day=1,
                section_type="knowledge",
                seq=1,
                title="Agent 卡",
                content="HNSW",
                anchor="day01:knowledge:1",
                char_count=4,
            )
        )
        db.add(
            AiLearningChunk(
                owner_user_id=PUBLIC_OWNER,
                origin="course",
                course_slug="java-basics",
                day=1,
                section_type="knowledge",
                seq=1,
                title="Java 卡",
                content="装箱拆箱",
                anchor="day01:knowledge:1",
                char_count=4,
            )
        )
        db.commit()

        repo = AiLearningRepository(db)
        agent_cards = repo.list_lesson_chunks(1, "slug_a", course_slug="agent-learning")
        java_cards = repo.list_lesson_chunks(1, "slug_a", course_slug="java-basics")
        check("agent Day1 只有 Agent 卡", [c.title for c in agent_cards] == ["Agent 卡"], [c.title for c in agent_cards])
        check("java Day1 只有 Java 卡", [c.title for c in java_cards] == ["Java 卡"], [c.title for c in java_cards])

        db.add(
            AiLearningProgress(
                user_id="slug_a",
                course_slug="java-basics",
                day=1,
                quiz_taken=True,
                quiz_score=3,
                quiz_total=3,
            )
        )
        db.commit()
        agent_passed = repo.list_passed_quiz_days("slug_a", course_slug="agent-learning")
        java_passed = repo.list_passed_quiz_days("slug_a", course_slug="java-basics")
        check("agent 未因 java 满分而通过", agent_passed == [], agent_passed)
        check("java Day1 已通过", java_passed == [1], java_passed)

        max_a, cur_a = ai_learning_service.derive_unlock(db, "slug_a", course_slug="agent-learning")
        max_j, cur_j = ai_learning_service.derive_unlock(db, "slug_a", course_slug="java-basics")
        check("agent 仍停在 Day1", (max_a, cur_a) == (0, 1), (max_a, cur_a))
        check("java 推进到 Day2", (max_j, cur_j) == (1, 2), (max_j, cur_j))

        from app.services.ai_learning_service import GenerationError

        try:
            ai_learning_service.generate_day_content(
                db, "slug_a", 2, run_llm=False, course_slug="java-basics",
            )
            check("java 生成应 404", False)
        except GenerationError as exc:
            check("java 生成被拒绝", exc.status_code == 404, exc.status_code)
    finally:
        db.close()


def main() -> int:
    print("== catalog ==")
    test_catalog()
    print("== parser ==")
    test_java_heading()
    print("== isolation ==")
    test_dual_course_isolation()
    if FAILURES:
        print(f"\n{len(FAILURES)} failed: {FAILURES}")
        return 1
    print("\nall passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
