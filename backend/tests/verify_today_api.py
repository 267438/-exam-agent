"""
首页「今日待办」HTTP 端到端验证（CHG-037）——不调用 LLM。

走真实的 FastAPI 路由（含鉴权、Pydantic 序列化），验证：
    1. 未登录 → 401
    2. 响应契约字段齐全、todos 已排序
    3. A 的私有到期复习卡不进入 B 的计数（跨用户隔离）
    4. 自定义课讲义状态透传（ready / not_generated）
    5. ★ 只读性：调用前后关键表行数与 users.seeded_at 全不变
    6. ★ 端点未挂 ensure_seeded：新用户调用后 seeded_at 仍为 NULL（未被播种写库）

⚠️ 全程在**数据库副本**上运行，不触碰 backend/exam_agent.db。运行：
    cd backend && python tests/verify_today_api.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

# ---- 必须在 import app.* 之前把 DATABASE_URL 指向副本 ----
SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}（需先执行 python -m scripts.ingest_ai_learning）")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="today_api_verify_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "today-api-verify-secret")

from datetime import date  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.models.ai_learning import (  # noqa: E402
    PUBLIC_OWNER,
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
)
from app.models.custom_course import (  # noqa: E402
    CustomCourse,
    CustomCourseLesson,
    CustomCourseProgress,
)
from app.models.llm_usage_event import LlmUsageEvent  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.services.custom_course_constants import LESSON_READY, STATUS_ACTIVE  # noqa: E402

# 副本来自真实库，新表可能尚未存在
Base.metadata.create_all(bind=engine)

from app.main import app  # noqa: E402

USER_A = "todayapi_user_a"
USER_B = "todayapi_user_b"
PASSWORD = "verify12345"

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"PASS | {name}")
    else:
        print(f"FAIL | {name}  → 期望 {expected}，实际 {actual}")
        failures.append(name)


def auth_headers(client: TestClient, username: str) -> dict:
    """注册（已存在则忽略）并登录，返回 Bearer 头。"""
    client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD, "display_name": username},
    )
    resp = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def snapshot(db) -> dict:
    """关键表行数 + users.seeded_at 快照（只读性证明用）。

    刻意用行数快照而非数据库文件 hash：SQLite 打开时可能改写文件头/WAL，
    hash 会因非业务写入而漂移，无法作为「未写库」的证据。
    """
    models = (
        AiLearningChunk,
        AiLearningProgress,
        AiLearningReview,
        CustomCourse,
        CustomCourseLesson,
        CustomCourseProgress,
        WrongQuestion,
        LlmUsageEvent,
        User,
    )
    snap = {m.__tablename__: db.query(m).count() for m in models}
    snap["users.seeded_at"] = sorted(
        (u.id, u.seeded_at.isoformat() if u.seeded_at else "")
        for u in db.query(User).all()
    )
    return snap


def seed() -> None:
    """预置：A 的私有到期复习卡、A 的一门进行中自定义课（Day1 讲义 ready）。"""
    today = date.today().isoformat()
    db = SessionLocal()
    try:
        # 平台课：A 的私有知识卡（仅 A 可见），今天到期
        chunk_a = AiLearningChunk(
            owner_user_id=USER_A,
            origin="user",
            day=1,
            section_type="knowledge",
            seq=1,
            title="A 的私有复习卡",
            content="仅 A 可见的内容",
            anchor="verify-today:a:m1",
        )
        db.add(chunk_a)
        db.flush()
        db.add(
            AiLearningReview(
                user_id=USER_A,
                chunk_id=chunk_a.id,
                due_date=today,
                interval_days=1,
                review_count=0,
                status="pending",
                is_weak=False,
            )
        )

        # 自定义课：A 有一门进行中的课，Day1 讲义 ready
        # （★ 只读性关键：讲义 ready 不能让聚合写入 studied_at）
        course = CustomCourse(
            user_id=USER_A,
            topic="验证主题",
            title="验证课程",
            level="beginner",
            source_mode="llm",
            status=STATUS_ACTIVE,
            outline={
                "title": "验证课程",
                "total_days": 3,
                "days": [
                    {
                        "day": i,
                        "title": f"Day {i}",
                        "objectives": [f"目标 {i}"],
                        "estimated_minutes": 45,
                    }
                    for i in range(1, 4)
                ],
            },
        )
        db.add(course)
        db.flush()
        db.add(
            CustomCourseLesson(
                user_id=USER_A,
                course_id=course.id,
                day=1,
                status=LESSON_READY,
                lesson_markdown="",
                knowledge_points=[],
                quiz=[],
            )
        )
        db.commit()
    finally:
        db.close()


def main() -> int:
    """跑全部断言。"""
    print("=" * 72)
    print("今日待办 HTTP 端到端验证（CHG-037）— 运行在数据库副本")
    print(f"副本库：{_TEST_DB}")
    print("=" * 72)

    seed()
    db = SessionLocal()
    try:
        # 预置公共 Day1 内容存在性由真实库保证；此处只确认预置成功
        print("\n--- 0. 预置数据 ---")
        check("A 的私有复习卡已落库", db.query(AiLearningChunk).filter(
            AiLearningChunk.owner_user_id == USER_A).count() == 1)
        check("A 的讲义行为 ready", db.query(CustomCourseLesson).filter(
            CustomCourseLesson.user_id == USER_A,
            CustomCourseLesson.status == LESSON_READY).count() == 1)

        # ==================== 1. 鉴权 ====================
        with TestClient(app) as client:
            print("\n--- 1. 未登录必须 401 ---")
            resp = client.get("/api/today")
            check("无 Authorization → 401", resp.status_code == 401, 401, resp.status_code)

            resp = client.get("/api/today", headers={"Authorization": "Bearer not-a-token"})
            check("伪造令牌 → 401", resp.status_code == 401, 401, resp.status_code)

            headers_a = auth_headers(client, USER_A)
            headers_b = auth_headers(client, USER_B)

            # 注册/登录会写 users 表，快照必须在登录之后取
            db.expire_all()
            before = snapshot(db)
            progress_before = db.query(CustomCourseProgress).count()

            # ==================== 2. 契约 ====================
            print("\n--- 2. 响应契约 ---")
            resp = client.get("/api/today", headers=headers_a)
            check("HTTP 200", resp.status_code == 200, 200, resp.status_code)
            body = resp.json()

            check("顶层含 as_of", "as_of" in body, True, list(body))
            check("as_of 为本地日期", body.get("as_of") == date.today().isoformat(),
                  date.today().isoformat(), body.get("as_of"))
            check("含 platform / reviews / courses / todos 四段",
                  all(k in body for k in ("platform", "reviews", "courses", "todos")), True, list(body))
            check("platform 含 completed 边界位", "completed" in body["platform"], True, body["platform"])
            check("platform.total_days=25", body["platform"]["total_days"] == 25,
                  25, body["platform"]["total_days"])
            check(
                "todos 按 priority 升序",
                [t["priority"] for t in body["todos"]] == sorted(t["priority"] for t in body["todos"]),
                "升序",
                [t["priority"] for t in body["todos"]],
            )
            check(
                "todos 每项都含 kind 与 priority",
                all("kind" in t and "priority" in t for t in body["todos"]),
                True,
                body["todos"],
            )

            # ==================== 3. 复习隔离 ====================
            print("\n--- 3. 跨用户隔离 ---")
            check("A 看得到自己的到期复习（≥1）", body["reviews"]["count"] >= 1,
                  "≥1", body["reviews"])
            reviews_a = body["reviews"]["count"]

            resp_b = client.get("/api/today", headers=headers_b)
            check("B 请求 HTTP 200", resp_b.status_code == 200, 200, resp_b.status_code)
            reviews_b = resp_b.json()["reviews"]["count"]
            check("B 看不到 A 的私有到期卡（B=0）", reviews_b == 0, 0, reviews_b)

            # ==================== 4. 自定义课状态透传 ====================
            print("\n--- 4. 自定义课讲义状态 ---")
            course_a = next(
                (c for c in body["courses"] if c["title"] == "验证课程"), None
            )
            check("A 的课程出现在 courses 列表", course_a is not None, "有", body["courses"])
            check("讲义 ready 透传为 ready",
                  course_a and course_a["lesson_status"] == LESSON_READY,
                  LESSON_READY, course_a and course_a["lesson_status"])
            check("该课产生 course_lesson 待办",
                  any(t["kind"] == "course_lesson" and t.get("course_title") == "验证课程"
                      for t in body["todos"]), True, body["todos"])
            check("B 的 courses 列表不含 A 的课程",
                  all(c["title"] != "验证课程" for c in resp_b.json()["courses"]),
                  True, resp_b.json()["courses"])

            # ==================== 5. 只读性 ====================
            print("\n--- 5. ★ 只读性（关键断言）---")
            db.expire_all()
            after = snapshot(db)
            check(
                "★ 讲义 ready 时未写入 custom_course_progress（studied_at 未被写）",
                db.query(CustomCourseProgress).count() == progress_before,
                progress_before,
                db.query(CustomCourseProgress).count(),
            )
            check(
                "★ 调用前后 users.seeded_at 全不变（端点未挂 ensure_seeded）",
                before["users.seeded_at"] == after["users.seeded_at"],
                before["users.seeded_at"],
                after["users.seeded_at"],
            )
            check(
                "★ 调用前后关键表行数全不变",
                {k: v for k, v in before.items() if k != "users.seeded_at"}
                == {k: v for k, v in after.items() if k != "users.seeded_at"},
                before,
                after,
            )
            check(
                "★ 新用户未被播种（seeded_at 仍为 NULL）",
                all(v == "" or i not in (USER_A, USER_B)
                    for i, v in after["users.seeded_at"]),
                "A/B 的 seeded_at 为空",
                after["users.seeded_at"],
            )

            print(f"\n（参考）A 到期复习 {reviews_a} 张；B {reviews_b} 张；待办 {len(body['todos'])} 条")
    finally:
        db.close()

    print("\n" + "=" * 72)
    if failures:
        print(f"FAILED：{len(failures)} 项未通过")
        for name in failures:
            print(f"  - {name}")
        return 1
    print("ALL PASS：今日待办 HTTP 端到端全部断言通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
