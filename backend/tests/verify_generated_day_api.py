"""
按需生成 Day 的 HTTP 层端到端验证。

与 `verify_ai_learning_api.py` 的区别：本脚本**不调用 LLM**——
直接往副本库预置一条 `pending_review` 的生成记录,然后走真实的
FastAPI 路由（含鉴权、Pydantic 序列化、BFF 之外的完整后端链路）验证
「读取 / 确认生效 / 弃用 / 跨用户隔离」是否按契约工作。

⚠️ 全程在**数据库副本**上运行,不触碰 backend/exam_agent.db。

运行：
    cd backend && python tests/verify_generated_day_api.py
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

SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}（需先执行 python -m scripts.ingest_ai_learning）")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_gen_api_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "generated-day-api-verify-secret")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.models import AiLearningProgress, User  # noqa: E402
from app.models.ai_learning import AiLearningChunk  # noqa: E402
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_PENDING_REVIEW,
    AiLearningGeneratedDay,
)
from app.services.security import hash_password  # noqa: E402

# 副本来自真实库,新表可能尚未存在
Base.metadata.create_all(bind=engine)

from app.main import app  # noqa: E402

USER_A = "genapi_user_a"
USER_B = "genapi_user_b"
#: 第三个用户：已通过 Day 1-4，但 Day 5 既无内容也无生成记录。
#: 用于回归「GET 不得触发生成」（若 GET 会生成，这里就会被静默生成出内容）。
USER_C = "genapi_user_c"
PASSWORD = "verify12345"
TARGET_DAY = 5

# 用于区分两个用户内容的标记（隔离断言就靠它们）
MARKER_A = "ZZMARKER_ONLY_A"
MARKER_B = "ZZMARKER_ONLY_B"

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def knowledge(i: int, marker: str) -> dict:
    """结构合法的知识点块（含用于隔离断言的内容标记）。

    ⚠️ 这里用的是**归一化后**的字段名（``content``）——入库的
    ``content_json`` 是 ``normalize_generated_day`` 的输出,
    而 LLM 原始输出的字段名是 ``content_markdown``（由校验层转换）。
    本脚本绕过 LLM 直接落库,所以必须按归一化后的形状构造。
    """
    return {
        "title": f"知识点 {i}：API 验证",
        "content": f"{marker} 用于接口验证的正文内容。" * 20,
        "sub_types": ["concept", "scenario"],
        "tags": ["verify"],
    }


def quiz_item(i: int, marker: str = "") -> dict:
    """结构合法的单选题。"""
    return {
        "question": f"{marker} 第 {i} 题题干".strip(),
        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
        "answer": "B",
        "explanation": f"第 {i} 题解析",
    }


def seed() -> None:
    """预置两个用户、进度（满分通过 Day 1-4）与各自的 Day 5 内容。

    ★ 为什么要给 B 也预置内容：`get_lesson` / `get_quiz` 会**按需触发生成**。
    若 B 在 Day 5 上既无内容又无生成记录,访问就会真的去调 LLM。
    给 B 一份自己的（带独立标记的）内容后,既避免了这个副作用,
    又能做更强的隔离断言——「B 看到的是自己的内容,而非 A 的」。
    """
    db = SessionLocal()
    from public_course_fixture import remove_public_days
    remove_public_days(db, range(5, 26))
    try:
        for uid in (USER_A, USER_B, USER_C):
            db.query(AiLearningProgress).filter(AiLearningProgress.user_id == uid).delete(
                synchronize_session=False
            )
            db.query(AiLearningGeneratedDay).filter(
                AiLearningGeneratedDay.user_id == uid
            ).delete(synchronize_session=False)
            db.query(AiLearningChunk).filter(
                AiLearningChunk.owner_user_id == uid
            ).delete(synchronize_session=False)
            db.query(User).filter(User.id == uid).delete(synchronize_session=False)
            db.add(
                User(
                    id=uid,
                    display_name=uid,
                    password_hash=hash_password(PASSWORD),
                    is_active=True,
                )
            )
            for d in range(1, TARGET_DAY):
                db.add(
                    AiLearningProgress(
                        user_id=uid,
                        day=d,
                        study_date="",
                        topic="t",
                        mastery_status="已掌握",
                        learned_points=[],
                        pending_route=[],
                        weak_points=[],
                        quiz_score=3,
                        quiz_total=3,
                        quiz_taken=True,
                    )
                )

        # A 的**待审**记录（直接落库,模拟「已经生成完毕、等待确认」）
        db.add(
            AiLearningGeneratedDay(
                user_id=USER_A,
                day=TARGET_DAY,
                status=STATUS_PENDING_REVIEW,
                topic="Chunking 策略与 Rerank 重排序",
                stage="RAG",
                difficulty="★★☆",
                content_json={
                    "review": [{"title": "Day 4 速查卡", "content": f"{MARKER_A} 要点。"}],
                    "knowledge": [
                        knowledge(1, MARKER_A),
                        knowledge(2, MARKER_A),
                        knowledge(3, MARKER_A),
                    ],
                    "exercise": [{"title": "练习目标", "content": f"{MARKER_A} 任务与验收。"}],
                    "strategy": [{"title": "学习策略说明", "content": f"{MARKER_A} 3 题全对。"}],
                },
                quiz=[quiz_item(1, MARKER_A), quiz_item(2, MARKER_A), quiz_item(3, MARKER_A)],
                raw_llm_output="{}",
                error_message="",
            )
        )

        # B 的**已生效**内容（直接落 chunk,带独立标记）。
        # 这样 B 在 Day 5 上「已有内容」→ 不会触发按需生成 → 不调用 LLM。
        b_blocks = [
            ("review", f"{MARKER_B} B 自己的速查卡。"),
            ("knowledge", f"{MARKER_B} B 自己的知识点正文。" * 20),
            ("exercise", f"{MARKER_B} B 自己的练习。"),
            ("strategy", f"{MARKER_B} B 自己的策略。"),
        ]
        for seq, (section_type, text) in enumerate(b_blocks):
            db.add(
                AiLearningChunk(
                    owner_user_id=USER_B,
                    origin="user",
                    day=TARGET_DAY,
                    section_type=section_type,
                    sub_types=[],
                    seq=seq,
                    title=f"{MARKER_B} {section_type}",
                    content=text,
                    options=[],
                    java_code="",
                    tags=[],
                    is_weak=False,
                    source_file="",
                    anchor=f"gen:{USER_B}:{TARGET_DAY}:{section_type}:{seq}",
                    char_count=len(text),
                )
            )
        for i in range(1, 4):
            db.add(
                AiLearningChunk(
                    owner_user_id=USER_B,
                    origin="user",
                    day=TARGET_DAY,
                    section_type="question",
                    sub_types=[],
                    seq=len(b_blocks) + i - 1,
                    title=f"题目 {i}",
                    content=quiz_item(i, MARKER_B)["question"],
                    options=quiz_item(i, MARKER_B)["options"],
                    java_code="",
                    tags=[],
                    is_weak=False,
                    source_file="",
                    anchor=f"gen:{USER_B}:{TARGET_DAY}:question:{i - 1}",
                    char_count=10,
                )
            )
        db.commit()
    finally:
        db.close()


def auth_headers(client: TestClient, username: str) -> dict:
    """注册（已存在则登录）并取 Bearer 令牌。"""
    client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD, "display_name": username},
    )
    resp = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def main() -> int:
    seed()
    client = TestClient(app)

    with client:
        headers_a = auth_headers(client, USER_A)
        headers_b = auth_headers(client, USER_B)

        # ==================== 1. 状态接口（只读）====================
        print("\n--- 1. GET /day-content/status（只读）---")
        resp = client.get(
            "/api/ai-learning/day-content/status",
            params={"day": TARGET_DAY},
            headers=headers_a,
        )
        check("HTTP 200", resp.status_code == 200, 200, resp.status_code)
        check(
            "状态为待审",
            resp.json().get("status") == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            resp.json().get("status"),
        )

        resp = client.get(
            "/api/ai-learning/day-content/status", params={"day": 9}, headers=headers_a
        )
        check("未解锁的天返回 404", resp.status_code == 404, 404, resp.status_code)

        # ==================== 2. 待审期间取课/取题 ====================
        print("\n--- 2. 待审期间取课/取题为空且带 generation_status ---")
        resp = client.get(
            "/api/ai-learning/lesson", params={"day": TARGET_DAY}, headers=headers_a
        )
        check("取课 HTTP 200（不再 404）", resp.status_code == 200, 200, resp.status_code)
        lesson = resp.json()
        check("sections 为空", len(lesson["sections"]) == 0, 0, len(lesson["sections"]))
        check(
            "generation_status 为待审",
            lesson["generation_status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            lesson["generation_status"],
        )

        resp = client.get(
            "/api/ai-learning/quiz", params={"day": TARGET_DAY}, headers=headers_a
        )
        check("取题 HTTP 200", resp.status_code == 200, 200, resp.status_code)
        quiz = resp.json()
        check("题目数为 0", len(quiz["questions"]) == 0, 0, len(quiz["questions"]))
        check(
            "generation_status 为待审",
            quiz["generation_status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            quiz["generation_status"],
        )

        # ==================== 3. 审阅全文（含答案）====================
        print("\n--- 3. GET /day-content/{day} 返回含答案的审阅视图 ---")
        resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_a)
        check("HTTP 200", resp.status_code == 200, 200, resp.status_code)
        review = resp.json()
        check("含 3 个知识点", len(review["knowledge"]) == 3, 3, len(review["knowledge"]))
        check("含 3 道题", len(review["quiz"]) == 3, 3, len(review["quiz"]))
        check(
            "题目带答案与解析",
            review["quiz"][0]["answer"] == "B" and bool(review["quiz"][0]["explanation"]),
            "answer=B 且有 explanation",
            review["quiz"][0],
        )

        # ==================== 4. 跨用户隔离 ====================
        print("\n--- 4. ★ B 访问 A 的生成记录一律 404 ---")
        resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_b)
        check("B 查看 A 的生成内容 404", resp.status_code == 404, 404, resp.status_code)
        resp = client.post(
            f"/api/ai-learning/day-content/{TARGET_DAY}/approve", headers=headers_b
        )
        check("B 无法确认 A 的内容（404）", resp.status_code == 404, 404, resp.status_code)

        # 两个用户各自的状态互不串台：A 待审、B 已有自己的内容
        status_a = client.get(
            "/api/ai-learning/day-content/status",
            params={"day": TARGET_DAY},
            headers=headers_a,
        ).json()["status"]
        status_b = client.get(
            "/api/ai-learning/day-content/status",
            params={"day": TARGET_DAY},
            headers=headers_b,
        ).json()["status"]
        check(
            "A 的状态为待审（自己的记录）",
            status_a == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            status_a,
        )
        check("B 的状态已是 active（B 自己的内容）", status_b == "active", "active", status_b)

        # ==================== 5. 确认生效 ====================
        print("\n--- 5. approve 后内容可学、可出题 ---")
        resp = client.post(
            f"/api/ai-learning/day-content/{TARGET_DAY}/approve", headers=headers_a
        )
        check("HTTP 200", resp.status_code == 200, 200, resp.status_code)
        body = resp.json()
        check("状态为 active", body["status"] == "active", "active", body["status"])
        check(
            "物化了 chunk",
            body["materialized_chunks"] > 0,
            ">0",
            body["materialized_chunks"],
        )

        resp = client.get(
            "/api/ai-learning/lesson", params={"day": TARGET_DAY}, headers=headers_a
        )
        lesson = resp.json()
        check("A 现在能取到课", len(lesson["sections"]) > 0, ">0", len(lesson["sections"]))
        check(
            "取课状态为 active",
            lesson["generation_status"] == "active",
            "active",
            lesson["generation_status"],
        )
        check(
            "取课内容确实是 A 生成的",
            all(MARKER_A in (s["content"] or "") for s in lesson["sections"]),
            f"全部含 {MARKER_A}",
            [MARKER_A in (s["content"] or "") for s in lesson["sections"]],
        )
        check(
            "取课的 prev_day 已把该天纳入内容序列",
            lesson["prev_day"] == TARGET_DAY - 1,
            TARGET_DAY - 1,
            lesson["prev_day"],
        )

        resp = client.get(
            "/api/ai-learning/quiz", params={"day": TARGET_DAY}, headers=headers_a
        )
        quiz = resp.json()
        check("A 现在能取到 3 道题", len(quiz["questions"]) == 3, 3, len(quiz["questions"]))
        check(
            "题面不泄漏答案",
            all("正确答案" not in (q["content"] or "") for q in quiz["questions"]),
            "无泄漏",
            [q["content"] for q in quiz["questions"]],
        )

        # ==================== 6. ★ 生效后 B 看到的仍是自己的内容 ====================
        print("\n--- 6. ★ 生效后 B 看到的是自己的内容,不是 A 的 ---")
        b_lesson = client.get(
            "/api/ai-learning/lesson", params={"day": TARGET_DAY}, headers=headers_b
        ).json()
        b_text = " ".join(s["content"] for s in b_lesson["sections"])
        check("B 取课非空（B 有自己的内容）", len(b_lesson["sections"]) > 0, ">0", len(b_lesson["sections"]))
        check("B 的取课内容含 B 的标记", MARKER_B in b_text, f"含 {MARKER_B}", MARKER_B in b_text)
        check(
            "★ B 的取课不含 A 的任何内容",
            MARKER_A not in b_text,
            f"不含 {MARKER_A}",
            MARKER_A in b_text,
        )

        b_quiz = client.get(
            "/api/ai-learning/quiz", params={"day": TARGET_DAY}, headers=headers_b
        ).json()
        b_quiz_text = " ".join(q["content"] for q in b_quiz["questions"])
        check(
            "B 的题面含 B 的标记",
            MARKER_B in b_quiz_text,
            f"含 {MARKER_B}",
            MARKER_B in b_quiz_text,
        )
        check(
            "★ B 的题面不含 A 的任何题目",
            MARKER_A not in b_quiz_text,
            f"不含 {MARKER_A}",
            MARKER_A in b_quiz_text,
        )

        # ==================== 7. 已生效后再次审核被拒 ====================
        print("\n--- 7. 已生效后再次 approve 被拒（409）且不产生重复卡片 ---")
        resp = client.post(
            f"/api/ai-learning/day-content/{TARGET_DAY}/approve", headers=headers_a
        )
        check("重复 approve 返回 409", resp.status_code == 409, 409, resp.status_code)
        lesson_after = client.get(
            "/api/ai-learning/lesson", params={"day": TARGET_DAY}, headers=headers_a
        ).json()
        check(
            "重复 approve 后取课条数不变（未翻倍）",
            len(lesson_after["sections"]) == len(lesson["sections"]),
            len(lesson["sections"]),
            len(lesson_after["sections"]),
        )

        # ==================== 8. ★ GET 不触发生成（审核意见 #2）====================
        print("\n--- 8. ★ GET 取课/取题不触发任何生成 ---")
        headers_c = auth_headers(client, USER_C)
        resp = client.get(
            "/api/ai-learning/lesson", params={"day": TARGET_DAY}, headers=headers_c
        )
        check("C 取课 HTTP 200", resp.status_code == 200, 200, resp.status_code)
        lesson_c = resp.json()
        check(
            "C 取课为空且状态为 missing（GET 未生成）",
            len(lesson_c["sections"]) == 0 and lesson_c["generation_status"] == "missing",
            "sections=0 且 missing",
            (len(lesson_c["sections"]), lesson_c["generation_status"]),
        )
        resp = client.get(
            "/api/ai-learning/quiz", params={"day": TARGET_DAY}, headers=headers_c
        )
        check("C 取题 HTTP 200", resp.status_code == 200, 200, resp.status_code)
        quiz_c = resp.json()
        check(
            "C 取题为空且状态为 missing（GET 未生成）",
            len(quiz_c["questions"]) == 0 and quiz_c["generation_status"] == "missing",
            "questions=0 且 missing",
            (len(quiz_c["questions"]), quiz_c["generation_status"]),
        )
        resp = client.get(
            "/api/ai-learning/day-content/status",
            params={"day": TARGET_DAY},
            headers=headers_c,
        )
        check(
            "C 的状态仍为 missing",
            resp.json()["status"] == "missing",
            "missing",
            resp.json()["status"],
        )
        # 直接查库确认 GET 没有留下任何生成记录
        check_db = SessionLocal()
        try:
            leftover = (
                check_db.query(AiLearningGeneratedDay)
                .filter(
                    AiLearningGeneratedDay.user_id == USER_C,
                    AiLearningGeneratedDay.day == TARGET_DAY,
                )
                .count()
            )
        finally:
            check_db.close()
        check("★ 多次 GET 后仍未产生生成记录", leftover == 0, 0, leftover)

        # ==================== 9. 弃用 ====================
        print("\n--- 9. reject 撤下内容 ---")
        resp = client.post(
            f"/api/ai-learning/day-content/{TARGET_DAY}/reject", headers=headers_a
        )
        check("HTTP 200", resp.status_code == 200, 200, resp.status_code)
        check(
            "状态为 rejected", resp.json()["status"] == "rejected", "rejected", resp.json()["status"]
        )
        resp = client.get(
            "/api/ai-learning/lesson", params={"day": TARGET_DAY}, headers=headers_a
        )
        check(
            "弃用后 A 也读不到内容",
            len(resp.json()["sections"]) == 0,
            0,
            len(resp.json()["sections"]),
        )

        # ==================== 10. 未登录被拒 ====================
        print("\n--- 10. 未登录访问被拒 ---")
        resp = client.get(
            "/api/ai-learning/day-content/status", params={"day": TARGET_DAY}
        )
        check("无令牌返回 401", resp.status_code == 401, 401, resp.status_code)

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] 按需生成 HTTP 端到端验证全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
