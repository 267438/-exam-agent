"""
按审查意见修订（Revise）的 **HTTP 层**端到端验证。

与 `test_generation_revision.py` 的分工：那个脚本在数据库副本上验证服务层行为，
本脚本走**真实 FastAPI 路由**（鉴权 + Pydantic 序列化 + 依赖注入），覆盖三个修订端点：

1. `POST /api/custom-courses/{id}/revise-outline`
   —— 200（详情里 outline 更新、``outline_ai_review`` 清空）/ 400 未审查 / 409 非 draft / 404 他人课程；
2. `POST /api/custom-courses/{id}/lessons/{day}/revise`
   —— 200（学习视图 quiz 无 answer 字段）/ 404 无讲义行 / 409 非 ready；
3. `POST /api/ai-learning/day-content/{day}/revise`
   —— 200（status=pending_review）/ 404 无记录 / 400 未审查。

⚠️ **绝不调用真实 LLM**：大纲/讲义修订替换 ``custom_course_llm.complete_json`` 模块属性，
Day 修订替换 ``ai_learning_service.complete_json`` 模块级名字（两个注入点刻意不同）；
桩内断言修订指令确实含 "JSON" 字样与审查 issue 的 target。
也**不触碰** backend/exam_agent.db（全程在副本库上），且不依赖已启动的后端服务
（TestClient 内嵌 app）。

运行：
    cd backend && python tests/verify_generation_revision_api.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from datetime import datetime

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

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_generation_revision_api_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "generation-revision-api-secret")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.models import AiLearningProgress, User  # noqa: E402
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_PENDING_REVIEW,
    AiLearningGeneratedDay,
)
from app.models.custom_course import CustomCourse, CustomCourseLesson  # noqa: E402
from app.services import custom_course_llm  # noqa: E402

# 副本来自真实库，新表可能尚未存在
Base.metadata.create_all(bind=engine)

import app.services.ai_learning_service as ai_learning_module  # noqa: E402

from app.main import app  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER_A = "genrevisionapi_a"
USER_B = "genrevisionapi_b"
PASSWORD = "verify12345"
TARGET_DAY = 5

#: 预置审查结论（直接写库，不走真实审查链路）；target 供桩断言「修订指令确实注入」
REVIEW_ISSUES = {
    "verdict": "fail",
    "score": 55,
    "summary": "第 2 题答案写错。",
    "issues": [
        {
            "severity": "high",
            "category": "correctness",
            "target": "第 2 题",
            "problem": "答案写错",
            "suggestion": "改为 B",
        }
    ],
}

REVIEWED_AT = datetime(2026, 9, 9, 9, 0, 0)

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


# ==================== 桩与造数助手 ====================


def outline_payload() -> dict:
    """结构合法的原始大纲（target_days=3）。"""
    return {
        "title": "API 验证课程",
        "total_days": 3,
        "days": [
            {
                "day": i,
                "title": f"第 {i} 天",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, 4)
        ],
        "assumptions": [],
        "follow_up_question": "",
    }


def revised_outline_payload() -> dict:
    """桩返回的「修订版大纲」。"""
    payload = outline_payload()
    payload["title"] = "修订后的大纲"
    payload["days"][1]["title"] = "修订后的第 2 天"
    return payload


def revised_lesson_payload() -> dict:
    """桩返回的「修订版讲义」：第 2 题答案改为 B（对应审查意见）。"""
    return {
        "lesson_markdown": "## 今日目标\n修订后的新正文。",
        "knowledge_points": ["新要点"],
        "quiz": [
            {
                "question": f"新题干 {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": "B" if i == 2 else "A",
                "explanation": "修订后的解析",
            }
            for i in range(1, 4)
        ],
        "quiz_spares": [
            {
                "question": f"备用新题干 {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": "B" if i == 2 else "A",
                "explanation": "修订后的解析",
            }
            for i in range(1, 4)
        ],
    }


def revised_day_payload(day: int) -> dict:
    """桩返回的「修订版 Day 内容」：可过 ``normalize_generated_day`` 硬校验。"""
    kp = {
        "title": "修订后的知识点",
        "content_markdown": "修订后的知识点正文，用于验证按审查意见修订。" * 20,
        "sub_types": ["concept"],
        "tags": ["revision"],
    }
    quiz = []
    for i in range(1, 4):
        quiz.append(
            {
                "question": f"修订后的题干 {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": "B" if i == 2 else "A",
                "explanation": "修订后的解析",
            }
        )
    return {
        "day": day,
        "topic": "RAG 基础",
        "stage": "阶段二",
        "difficulty": "★★☆",
        "review": [{"title": "修订后的速查卡", "content": "修订后的要点。"}],
        "knowledge": [kp, kp, kp],
        "exercise": [{"title": "练习", "content": "修订后的任务。"}],
        "strategy": [{"title": "策略", "content": "3 题全对。"}],
        "quiz": quiz,
    }


def assert_revision_prompt(user_prompt: str) -> None:
    """断言修订指令确实被注入：含 JSON 字样（json_object 前提）与 issue 的 target。"""
    assert "JSON" in user_prompt, "修订 user_prompt 缺少 JSON 字样"
    assert "第 2 题" in user_prompt, "审查 issue 的 target 未注入修订指令"


def outline_lesson_stub(system, user_prompt, temperature=0.3, retries=1):
    """大纲/讲义修订共用桩：按 user_prompt 内容区分，返回对应的修改版生成物。

    两个端点都经 ``custom_course_llm.complete_json`` **模块属性**调用，
    替换该属性即可拦截（与 Day 修订的注入点刻意不同）。
    """
    assert_revision_prompt(user_prompt)
    if "lesson_markdown" in user_prompt:
        return revised_lesson_payload()
    return revised_outline_payload()


def day_stub(system, user_prompt, temperature=0.3, retries=1):
    """Day 修订桩：``ai_learning_service`` 顶部 from-import 了 complete_json，
    必须替换该模块级名字（而非 custom_course_llm 上的属性）才生效。"""
    assert_revision_prompt(user_prompt)
    return revised_day_payload(TARGET_DAY)


def generated_content() -> dict:
    """Day 造数用的 ``content_json``（结构对齐归一化后的形状）。"""
    return {
        "review": [{"title": "速查卡", "content": "要点。"}],
        "knowledge": [
            {"title": f"知识点 {i}", "content": "正文。" * 50, "sub_types": [], "tags": []}
            for i in range(1, 4)
        ],
        "exercise": [{"title": "练习", "content": "任务。"}],
        "strategy": [{"title": "策略", "content": "3 题全对。"}],
    }


def generated_quiz() -> list[dict]:
    """Day 造数用的小测题目（含答案与解析）。"""
    return [
        {
            "question": f"旧题干 {i}",
            "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
            "answer": "A",
            "explanation": "解析",
        }
        for i in range(1, 4)
    ]


def lesson_quiz() -> list[dict]:
    """讲义造数用的小测题目。"""
    return [
        {
            "question": f"旧题干 {i}",
            "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
            "answer": "A",
            "explanation": "解析",
        }
        for i in range(1, 4)
    ]


def seed() -> dict:
    """预置全部造数，返回各资源 id。

    清单：
    - A/B 两个账号（直接建行，API 注册会 409 并被忽略，登录走同一口令）；
    - A 的平台学习进度 Day 1-4 满分通过（current_day = TARGET_DAY）；
    - draft_reviewed：A 的草稿课 + 已审出 issues（大纲 200 用例）；
    - draft_unreviewed：A 的草稿课，从未审查（大纲 400 用例）；
    - active_outline：A 的已开课 + 已审出 issues（大纲 409 用例）；
    - lesson_course：A 的已开课，Day 1 ready + issues（讲义 200）、
      Day 2 generating（讲义 409）、Day 3 无讲义行（讲义 404），
      进度 Day 1-2 已通过使 current_day=3（否则 Day 2 会被门控拦成 404）；
    - Day TARGET_DAY：pending_review + 已审出 issues（Day 200 用例）；
    - Day 4：pending_review 但未审查（Day 400 用例，审查检查先于门控）；
    - Day 6 无记录（Day 404 用例）。
    """
    db = SessionLocal()
    try:
        for name in (USER_A, USER_B):
            db.add(User(id=name, display_name=name, password_hash=hash_password(PASSWORD)))
        # 平台学习门控：Day 1-4 满分通过 → current_day = 5
        for d in range(1, TARGET_DAY):
            db.add(
                AiLearningProgress(
                    user_id=USER_A,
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

        def make_course(user_id: str, status: str, title: str, with_review: bool) -> CustomCourse:
            """插入一门自定义课程；with_review=True 时写入已审出的审查结论。"""
            course = CustomCourse(
                user_id=user_id,
                topic="验证主题",
                title=title,
                level="beginner",
                target_days=3,
                daily_minutes=45,
                description="",
                learner_identity="",
                source_mode="llm",
                status=status,
                outline=outline_payload(),
                assumptions=[],
                follow_up_question="",
                raw_outline_llm="{}",
            )
            if with_review:
                course.outline_ai_review = REVIEW_ISSUES
                course.outline_ai_reviewed_at = REVIEWED_AT
                course.outline_ai_review_model = "old-review-model"
            db.add(course)
            return course

        draft_reviewed = make_course(USER_A, "draft", "草稿（已审）", True)
        draft_unreviewed = make_course(USER_A, "draft", "草稿（未审）", False)
        active_outline = make_course(USER_A, "active", "已开课（大纲 409 用例）", True)
        lesson_course = make_course(USER_A, "active", "已开课（讲义用例）", False)
        db.flush()

        # Day 1：ready 讲义 + 已审出 issues（讲义 200 用例）
        lesson_ready = CustomCourseLesson(
            course_id=lesson_course.id,
            user_id=USER_A,
            day=1,
            status="ready",
            lesson_markdown="## 今日目标\n旧正文。",
            knowledge_points=["旧要点"],
            quiz=lesson_quiz(),
            raw_llm_output="{}",
            error_message="",
        )
        lesson_ready.ai_review = REVIEW_ISSUES
        lesson_ready.ai_reviewed_at = REVIEWED_AT
        lesson_ready.ai_review_model = "old-review-model"
        db.add(lesson_ready)
        # Day 2：生成中（讲义 409 用例）
        db.add(
            CustomCourseLesson(
                course_id=lesson_course.id,
                user_id=USER_A,
                day=2,
                status="generating",
                lesson_markdown="",
                knowledge_points=[],
                quiz=[],
                raw_llm_output="",
                error_message="",
            )
        )
        # 进度：Day 1-2 已通过 → current_day = 3，Day 2/3 才能走到状态检查
        from app.models.custom_course import CustomCourseProgress

        for d in (1, 2):
            db.add(
                CustomCourseProgress(
                    user_id=USER_A,
                    course_id=lesson_course.id,
                    day=d,
                    quiz_score=3,
                    quiz_total=3,
                    quiz_taken=True,
                    passed=True,
                    answers=[],
                )
            )

        # Day TARGET_DAY：待审 + 已审出 issues（Day 200 用例）
        day_row = AiLearningGeneratedDay(
            user_id=USER_A,
            day=TARGET_DAY,
            status=STATUS_PENDING_REVIEW,
            topic="RAG 基础",
            stage="阶段二",
            difficulty="★★☆",
            content_json=generated_content(),
            quiz=generated_quiz(),
            raw_llm_output="{}",
            error_message="",
        )
        db.add(day_row)
        db.flush()
        day_row.ai_review = REVIEW_ISSUES
        day_row.ai_reviewed_at = REVIEWED_AT
        day_row.ai_review_model = "old-review-model"

        # Day 4：待审但未审查（Day 400 用例）
        db.add(
            AiLearningGeneratedDay(
                user_id=USER_A,
                day=4,
                status=STATUS_PENDING_REVIEW,
                topic="未审稿",
                stage="阶段二",
                difficulty="★★☆",
                content_json=generated_content(),
                quiz=generated_quiz(),
                raw_llm_output="{}",
                error_message="",
            )
        )
        db.commit()
        return {
            "draft_reviewed": draft_reviewed.id,
            "draft_unreviewed": draft_unreviewed.id,
            "active_outline": active_outline.id,
            "lesson_course": lesson_course.id,
        }
    finally:
        db.close()


def auth_headers(client: TestClient, username: str) -> dict:
    """注册（已存在则忽略 409）并登录取 Bearer 令牌。"""
    client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD, "display_name": username},
    )
    resp = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def main() -> int:
    """跑完全部 HTTP 用例并汇总。"""
    ids = seed()

    # 安装 LLM 桩（保存原值，结束后恢复）
    original_complete = custom_course_llm.complete_json
    original_day_complete = ai_learning_module.complete_json
    custom_course_llm.complete_json = outline_lesson_stub
    ai_learning_module.complete_json = day_stub

    client = TestClient(app)
    try:
        with client:
            headers_a = auth_headers(client, USER_A)
            headers_b = auth_headers(client, USER_B)

            # ==================== 1. 大纲修订 ====================
            print("\n--- 1. 大纲修订（POST /custom-courses/{id}/revise-outline）---")
            resp = client.post(
                f"/api/custom-courses/{ids['draft_reviewed']}/revise-outline", headers=headers_a
            )
            check("POST 修订大纲 → 200", resp.status_code == 200, 200, resp.status_code)
            body = resp.json()
            check(
                "详情里 outline 已更新为修订版",
                body.get("outline", {}).get("title") == "修订后的大纲",
                "修订后的大纲",
                body.get("outline", {}).get("title"),
            )
            check("详情里 outline_ai_review 已清空", body.get("outline_ai_review") == {}, {}, body.get("outline_ai_review"))
            check("详情里 outline_ai_reviewed_at 已清空", body.get("outline_ai_reviewed_at") == "")
            check("详情里 outline_ai_review_model 已清空", body.get("outline_ai_review_model") == "")

            resp = client.post(
                f"/api/custom-courses/{ids['draft_unreviewed']}/revise-outline", headers=headers_a
            )
            check("未审查的大纲 → 400", resp.status_code == 400, 400, resp.status_code)

            resp = client.post(
                f"/api/custom-courses/{ids['active_outline']}/revise-outline", headers=headers_a
            )
            check("非 draft 大纲 → 409", resp.status_code == 409, 409, resp.status_code)
            detail = resp.json()["detail"]
            check(
                # revise_outline 的 conflict 未带 code → detail 是字符串（与审查接口的 dict 形态不同）
                "409 detail 为中文冲突信息（字符串形态）",
                isinstance(detail, str) and "修订" in detail,
                "含『修订』的字符串",
                detail,
            )

            resp = client.post(
                f"/api/custom-courses/{ids['draft_reviewed']}/revise-outline", headers=headers_b
            )
            check("他人课程修订 → 404（不是 403）", resp.status_code == 404, 404, resp.status_code)

            # ==================== 2. 讲义修订 ====================
            print("\n--- 2. 讲义修订（POST /custom-courses/{id}/lessons/{day}/revise）---")
            resp = client.post(
                f"/api/custom-courses/{ids['lesson_course']}/lessons/1/revise", headers=headers_a
            )
            check("POST 修订讲义 → 200", resp.status_code == 200, 200, resp.status_code)
            body = resp.json()
            check(
                "学习视图正文已更新",
                "修订后的新正文" in (body.get("lesson_markdown") or ""),
            )
            check(
                "★ 学习视图 quiz 无 answer 字段",
                all("answer" not in q for q in body.get("quiz", [])),
            )
            check("学习视图 quiz 仍无 explanation 字段", all("explanation" not in q for q in body.get("quiz", [])))
            check("学习视图状态仍为 ready", body.get("status") == "ready", "ready", body.get("status"))

            resp = client.get(
                f"/api/custom-courses/{ids['lesson_course']}/lessons/1/ai-review", headers=headers_a
            )
            check(
                "修订后只读审查接口结论为空（旧意见已失效）",
                resp.status_code == 200 and resp.json().get("review") == {},
                {},
                resp.json().get("review") if resp.status_code == 200 else resp.status_code,
            )

            resp = client.post(
                f"/api/custom-courses/{ids['lesson_course']}/lessons/3/revise", headers=headers_a
            )
            check("无讲义行 → 404", resp.status_code == 404, 404, resp.status_code)

            resp = client.post(
                f"/api/custom-courses/{ids['lesson_course']}/lessons/2/revise", headers=headers_a
            )
            check("讲义生成中 → 409", resp.status_code == 409, 409, resp.status_code)
            check(
                "409 带 code=not_ready",
                resp.json()["detail"].get("code") == "not_ready",
                "not_ready",
                resp.json()["detail"].get("code"),
            )

            resp = client.post(
                f"/api/custom-courses/{ids['lesson_course']}/lessons/1/revise", headers=headers_b
            )
            check("他人讲义修订 → 404", resp.status_code == 404, 404, resp.status_code)

            # ==================== 3. Day 内容修订 ====================
            print("\n--- 3. Day 内容修订（POST /ai-learning/day-content/{day}/revise）---")
            resp = client.post(
                f"/api/ai-learning/day-content/{TARGET_DAY}/revise", headers=headers_a
            )
            check("POST 修订 Day 内容 → 200", resp.status_code == 200, 200, resp.status_code)
            check(
                "响应 status=pending_review",
                resp.json().get("status") == "pending_review",
                "pending_review",
                resp.json().get("status"),
            )

            resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_a)
            check("修订后审阅 GET → 200", resp.status_code == 200, 200, resp.status_code)
            body = resp.json()
            check(
                "内容已更新为修订版（Pydantic 带出 knowledge）",
                (body.get("knowledge") or [{}])[0].get("title") == "修订后的知识点",
                "修订后的知识点",
                (body.get("knowledge") or [{}])[0].get("title"),
            )
            check("修订后 AI 审查结论已清空", body.get("ai_review") == {}, {}, body.get("ai_review"))

            resp = client.post("/api/ai-learning/day-content/6/revise", headers=headers_a)
            check("无生成记录 → 404", resp.status_code == 404, 404, resp.status_code)

            resp = client.post("/api/ai-learning/day-content/4/revise", headers=headers_a)
            check("未审查的 Day → 400", resp.status_code == 400, 400, resp.status_code)

            resp = client.post(
                f"/api/ai-learning/day-content/{TARGET_DAY}/revise", headers=headers_b
            )
            check("他人 Day 修订 → 404", resp.status_code == 404, 404, resp.status_code)
    finally:
        # 恢复桩（进程退出前保持环境干净）
        custom_course_llm.complete_json = original_complete
        ai_learning_module.complete_json = original_day_complete

    print()
    if failures:
        print(f"失败 {len(failures)} 项：")
        for name in failures:
            print(f"  - {name}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
