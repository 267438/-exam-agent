"""
学习内容接口（/api/ai-learning/lesson）的回归测试。

覆盖：
  1. 缺省取「当前应学习的 Day」，与 /quiz 口径一致；
  2. 内容块顺序 = 笔记文档顺序（review → knowledge → exercise → strategy）；
  3. 小测题目（question）与 25 天路线表（route）不得混入学习内容；
  4. prev_day / next_day 指向有内容的相邻天；
  5. 笔记未覆盖的 Day 返回 None（API 层转 404）。

在**数据库副本**上运行，不触碰 backend/exam_agent.db。
运行：cd backend && python tests/test_lesson_service.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}（需先执行 python -m scripts.ingest_ai_learning）")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_lesson_test_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"

from app.core.database import SessionLocal  # noqa: E402
from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()
from app.models.ai_learning import AiLearningProgress  # noqa: E402
from app.repositories.ai_learning_repository import LESSON_SECTION_TYPES  # noqa: E402
from app.services.ai_learning_service import DayLockedError, ai_learning_service  # noqa: E402

# CHG-010：user_id 现为必填参数。本测试断言的是唯一历史学习者（迁移后的真实账号）的数据。
TEST_USER = "huxiaodong"

FAILURES: list[str] = []


def check(label: str, actual, expected) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def unlock_through(db, last_passed: int) -> None:
    """把 1..last_passed 标为满分，使 current_day = last_passed + 1。"""
    for d in (1, 2, 3, 4):
        row = (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == TEST_USER, AiLearningProgress.day == d)
            .first()
        )
        if row is None:
            row = AiLearningProgress(
                user_id=TEST_USER,
                day=d,
                study_date="",
                mastery_status="待评估",
                learned_points=[],
                pending_route=[],
                weak_points=[],
                source_file="",
            )
            db.add(row)
        if d <= last_passed:
            row.quiz_score = 3.0
            row.quiz_total = 3
            row.quiz_taken = True
        else:
            row.quiz_score = None
            row.quiz_total = None
            row.quiz_taken = False
    db.commit()


def main() -> int:
    db = SessionLocal()
    try:
        # 门控只认小测满分：先通过 Day 1-3，才能合法读取 Day 4
        unlock_through(db, 3)

        print("--- 1. 缺省 day 与 /quiz 一致，且内容块顺序为文档顺序 ---")
        lesson = ai_learning_service.get_lesson(db, TEST_USER)
        quiz = ai_learning_service.get_quiz(db, TEST_USER)
        check("缺省 day == 小测缺省 day", lesson["day"], quiz["day"])

        types = [s["section_type"] for s in lesson["sections"]]
        print(f"      内容块顺序 = {types}")
        order = {t: i for i, t in enumerate(LESSON_SECTION_TYPES)}
        check("顺序单调不减（即文档顺序）", types == sorted(types, key=lambda t: order[t]), True)
        check("不含小测/路线块", all(t in LESSON_SECTION_TYPES for t in types), True)
        check("知识点数 > 0", lesson["knowledge_count"] > 0, True)
        check("总字数 > 0", lesson["total_chars"] > 0, True)
        check(
            "总字数 == 各块之和",
            lesson["total_chars"],
            sum(s["char_count"] for s in lesson["sections"]),
        )
        check(
            "每块标签非空",
            all(s["section_label"] for s in lesson["sections"]),
            True,
        )
        check(
            "知识点块带 sub_types",
            all(
                s["sub_types"] for s in lesson["sections"] if s["section_type"] == "knowledge"
            ),
            True,
        )

        print("--- 2. prev / next 指向有内容的相邻天 ---")
        days = ai_learning_service.get_lesson(db, TEST_USER, day=1)
        check("Day 1 无 prev", days["prev_day"], None)
        check("Day 1 next 为 2", days["next_day"], 2)
        last = ai_learning_service.get_lesson(db, TEST_USER, day=4)
        check("Day 4 prev 为 3", last["prev_day"], 3)

        print("--- 3. 每一边界天都能取到内容 ---")
        for d in (1, 2, 3, 4):
            item = ai_learning_service.get_lesson(db, TEST_USER, day=d)
            check(f"Day {d} 有内容", bool(item and item["sections"]), True)

        print("--- 4. 未覆盖的后续天：锁定（不再因「无内容」而泄漏可探测性）---")
        try:
            ai_learning_service.get_lesson(db, TEST_USER, day=10)
            check("Day 10 应锁定", False, True)
        except DayLockedError as exc:
            check("Day 10 抛 DayLockedError", exc.day, 10)
        try:
            ai_learning_service.get_lesson(db, TEST_USER, day=25)
            check("Day 25 应锁定", False, True)
        except DayLockedError as exc:
            check("Day 25 抛 DayLockedError", exc.day, 25)

        print("--- 5. 与进度联动：status 口径与 /progress 一致 ---")
        progress = ai_learning_service.get_progress_summary(db, TEST_USER)
        status_by_day = {d["day"]: d["status"] for d in progress["days"]}
        for d in (1, 2, 3, 4):
            check(
                f"Day {d} status 一致",
                ai_learning_service.get_lesson(db, TEST_USER, day=d)["status"],
                status_by_day[d],
            )
    finally:
        db.close()

    shutil.rmtree(_TMP_DIR, ignore_errors=True)

    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
