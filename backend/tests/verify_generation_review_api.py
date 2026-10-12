"""
生成内容 AI 审查（CHG-026）的 **HTTP 层**端到端验证。

与 `test_generation_review.py` 的分工：那个脚本验证服务与仓储的行为，
本脚本走**真实 FastAPI 路由**（鉴权 + Pydantic 序列化 + 依赖注入），
重点验证三件只在这一层才暴露的事：

1. `GeneratedDayResponse` 是否**真的带得出** ``ai_review*``——
   Pydantic 会静默丢掉未声明的字段，service 里加了不算数；
2. `GET /lessons/{day}` 的响应体里**没有** ``ai_review`` / ``outline_ai_review``
   （学习视图的契约是「quiz 无答案」，塞进审查意见就破坏了它）；
3. 未配置 ``REVIEW_LLM_*`` 时三个 POST 都是 **503**，且详情 GET 的
   ``ai_review_available=false``。

⚠️ **不调用真实审查模型**（用桩替换 `generation_review_service._review_llm`），
也**不触碰** backend/exam_agent.db（全程在副本库上）。

运行：
    cd backend && python tests/verify_generation_review_api.py
"""

from __future__ import annotations

import json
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

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_generation_review_api_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "generation-review-api-secret")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_PENDING_REVIEW,
    AiLearningGeneratedDay,
)
from app.models.custom_course import CustomCourse, CustomCourseLesson  # noqa: E402
from app.services import generation_review_service as srv_module  # noqa: E402

# 副本来自真实库，新表可能尚未存在
Base.metadata.create_all(bind=engine)

from app.main import app  # noqa: E402

USER_A = "genreviewapi_a"
USER_B = "genreviewapi_b"
PASSWORD = "verify12345"
TARGET_DAY = 5

REVIEW_BASE_URL = "https://review.vendor.example/v1"
REVIEW_API_KEY = "review-api-test-key"
REVIEW_MODEL_NAME = "review-vendor-model-api"

REVIEW_REPLY = {
    "verdict": "warn",
    "score": 71,
    "summary": "整体可用，建议核实第 3 题的解析。",
    "issues": [
        {
            "severity": "high",
            "category": "correctness",
            "target": "第 3 题",
            "problem": "解析与答案不一致",
            "suggestion": "改成 B 或重写解析",
        }
    ],
}

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


class StubReviewLLM:
    """审查模型桩：不联网，固定返回 ``REVIEW_REPLY``。"""

    def __init__(self, on_call=None) -> None:
        self.on_call = on_call
        self.calls: list[dict] = []

    def chat_completion(self, messages, **kwargs) -> str:
        """记录请求并返回固定 JSON。"""
        self.calls.append({"messages": messages, "kwargs": kwargs})
        if self.on_call:
            self.on_call()
        return json.dumps(REVIEW_REPLY, ensure_ascii=False)


def install_stub(on_call=None) -> StubReviewLLM:
    """安装审查模型桩并确保「已配置」状态。"""
    settings.review_llm_base_url = REVIEW_BASE_URL
    settings.review_llm_api_key = REVIEW_API_KEY
    settings.review_llm_model_name = REVIEW_MODEL_NAME
    stub = StubReviewLLM(on_call)
    srv_module._review_llm = stub
    return stub


def outline_payload(total_days: int = 3) -> dict:
    """结构合法的大纲。"""
    return {
        "title": "API 验证课程",
        "total_days": total_days,
        "days": [
            {
                "day": i,
                "title": f"第 {i} 天",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, total_days + 1)
        ],
        "assumptions": [],
        "follow_up_question": "",
    }


def seed() -> dict:
    """预置：A 的 draft 课程、A 的 active 课程 + 就绪讲义、A 的待审 Day、B 的 active 课程。"""
    db = SessionLocal()
    try:
        draft = CustomCourse(
            user_id=USER_A,
            topic="验证主题",
            title="API 验证课程",
            level="beginner",
            target_days=3,
            daily_minutes=45,
            description="",
            learner_identity="",
            source_mode="llm",
            status="draft",
            outline=outline_payload(),
            assumptions=[],
            follow_up_question="",
            raw_outline_llm="{}",
        )
        active = CustomCourse(
            user_id=USER_A,
            topic="验证主题",
            title="API 验证课程（已开课）",
            level="beginner",
            target_days=3,
            daily_minutes=45,
            description="",
            learner_identity="",
            source_mode="llm",
            status="active",
            outline=outline_payload(),
            assumptions=[],
            follow_up_question="",
            raw_outline_llm="{}",
        )
        other = CustomCourse(
            user_id=USER_B,
            topic="他人主题",
            title="他人的课程",
            level="beginner",
            target_days=3,
            daily_minutes=45,
            description="",
            learner_identity="",
            source_mode="llm",
            status="active",
            outline=outline_payload(),
            assumptions=[],
            follow_up_question="",
            raw_outline_llm="{}",
        )
        db.add_all([draft, active, other])
        db.commit()

        db.add(
            CustomCourseLesson(
                course_id=active.id,
                user_id=USER_A,
                day=1,
                status="ready",
                lesson_markdown="## 今日目标\n验证用正文。",
                knowledge_points=["要点"],
                quiz=[
                    {
                        "question": f"题干 {i}",
                        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                        "answer": "A",
                        "explanation": "解析",
                    }
                    for i in range(1, 4)
                ],
                raw_llm_output="{}",
                error_message="",
            )
        )
        # Day 2：讲义正在同步生成（模拟「首次打开某一天」的窗口）
        db.add(
            CustomCourseLesson(
                course_id=active.id,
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
        db.add(
            AiLearningGeneratedDay(
                user_id=USER_A,
                day=TARGET_DAY,
                status=STATUS_PENDING_REVIEW,
                topic="RAG 基础",
                stage="阶段二",
                difficulty="★★☆",
                content_json={
                    "review": [{"title": "速查卡", "content": "要点。"}],
                    "knowledge": [
                        {"title": f"知识点 {i}", "content": "正文。" * 50, "sub_types": [], "tags": []}
                        for i in range(1, 4)
                    ],
                    "exercise": [{"title": "练习", "content": "任务。"}],
                    "strategy": [{"title": "策略", "content": "3 题全对。"}],
                },
                quiz=[
                    {
                        "question": f"题干 {i}",
                        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                        "answer": "A",
                        "explanation": "解析",
                    }
                    for i in range(1, 4)
                ],
                raw_llm_output="{}",
                error_message="",
            )
        )
        # Day 7：生成中（用于验证 Day 审查的 409 not_ready 分支）
        db.add(
            AiLearningGeneratedDay(
                user_id=USER_A,
                day=7,
                status="generating",
                topic="生成中",
                stage="阶段二",
                difficulty="★★☆",
                content_json={},
                quiz=[],
                raw_llm_output="",
                error_message="",
            )
        )
        db.commit()
        return {"draft": draft.id, "active": active.id, "other": other.id}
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
    ids = seed()
    install_stub()
    client = TestClient(app)

    try:
        with client:
            headers_a = auth_headers(client, USER_A)
            headers_b = auth_headers(client, USER_B)

            # ==================== 0. 未审查时的只读契约 ====================
            #
            # ★ 这一段专治「假已审」：`review` 若在响应模型里声明成带默认值的
            # `GenerationReview`，Pydantic 会把服务层的 `{}` **补齐成完整结论**
            # （verdict 默认 "warn"），从未审查的内容就会被渲染成
            # 「有可疑点 / 评分 0」——一份凭空的审查结论。
            print("\n--- 0. 从未审查时：结论必须是空对象 ---")
            resp = client.get(
                f"/api/custom-courses/{ids['active']}/lessons/1/ai-review", headers=headers_a
            )
            empty_lesson = resp.json()
            check("未审过的讲义只读接口 → 200", resp.status_code == 200, 200, resp.status_code)
            check(
                "★ 未审过时 review 必须是 {}（不得被补齐成 verdict=warn）",
                empty_lesson.get("review") == {},
                {},
                empty_lesson.get("review"),
            )
            check("未审过时 reviewed_at 为空串", empty_lesson.get("reviewed_at") == "")
            check("未审过时 model 为空串", empty_lesson.get("model") == "")

            # 讲义正在生成（非 ready）：只读接口允许读，但结论必须是空对象
            resp = client.get(
                f"/api/custom-courses/{ids['active']}/lessons/2/ai-review", headers=headers_a
            )
            check("generating 讲义只读接口 → 200", resp.status_code == 200, 200, resp.status_code)
            check(
                "generating 讲义不得伪装成有结论",
                resp.json().get("review") == {},
                {},
                resp.json().get("review"),
            )

            resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_a)
            check(
                "★ 未审过的 Day 内容 ai_review 必须是 {}",
                resp.json().get("ai_review") == {},
                {},
                resp.json().get("ai_review"),
            )

            # ==================== 1. 大纲审查 ====================
            print("\n--- 1. 大纲审查（POST /custom-courses/{id}/review-outline）---")
            resp = client.get(f"/api/custom-courses/{ids['draft']}", headers=headers_a)
            body = resp.json()
            check("详情 GET 带配置投影", body.get("ai_review_available") is True)
            check("详情 GET 带审查模型名", body.get("ai_review_model_name") == REVIEW_MODEL_NAME)
            check("未审查时 outline_ai_review 为空对象", body.get("outline_ai_review") == {}, {}, body.get("outline_ai_review"))

            resp = client.post(
                f"/api/custom-courses/{ids['draft']}/review-outline", headers=headers_a
            )
            check("POST 审查大纲 → 200", resp.status_code == 200, 200, resp.status_code)
            payload = resp.json()
            check("响应含归一化结论", payload["review"]["verdict"] == "warn")
            check("响应含 score", payload["review"]["score"] == 71)
            check("响应含审查模型名", payload["model"] == REVIEW_MODEL_NAME)
            check("响应含审查时刻", bool(payload["reviewed_at"]))

            resp = client.get(f"/api/custom-courses/{ids['draft']}", headers=headers_a)
            body = resp.json()
            check(
                "刷新详情后结论仍在（outline_ai_review）",
                (body.get("outline_ai_review") or {}).get("verdict") == "warn",
            )
            check("详情带审查时刻", bool(body.get("outline_ai_reviewed_at")))
            check("详情带审查模型名", body.get("outline_ai_review_model") == REVIEW_MODEL_NAME)

            resp = client.post(
                f"/api/custom-courses/{ids['draft']}/review-outline", headers=headers_b
            )
            check("他人课程审查 → 404（不是 403）", resp.status_code == 404, 404, resp.status_code)

            resp = client.post(
                f"/api/custom-courses/{ids['active']}/review-outline", headers=headers_a
            )
            check("非 draft 大纲 → 409", resp.status_code == 409, 409, resp.status_code)
            check("409 带 code=not_draft", resp.json()["detail"].get("code") == "not_draft")

            # ==================== 2. 讲义审查 ====================
            print("\n--- 2. 讲义审查（POST /custom-courses/{id}/lessons/{day}/review）---")
            resp = client.post(
                f"/api/custom-courses/{ids['active']}/lessons/1/review", headers=headers_a
            )
            check("POST 审查讲义 → 200", resp.status_code == 200, 200, resp.status_code)
            check("讲义审查结论有效", resp.json()["review"]["verdict"] == "warn")

            resp = client.get(
                f"/api/custom-courses/{ids['active']}/lessons/1/ai-review", headers=headers_a
            )
            check("只读接口 → 200", resp.status_code == 200, 200, resp.status_code)
            review_body = resp.json()
            check("只读接口读回结论", (review_body.get("review") or {}).get("score") == 71)
            check("只读接口带配置投影", review_body.get("ai_review_available") is True)
            check(
                "只读接口带模型名（供按钮旁明示）",
                review_body.get("ai_review_model_name") == REVIEW_MODEL_NAME,
            )

            resp = client.post(
                f"/api/custom-courses/{ids['active']}/lessons/3/review", headers=headers_a
            )
            check("无讲义行 → 404", resp.status_code == 404, 404, resp.status_code)

            resp = client.post(
                f"/api/custom-courses/{ids['active']}/lessons/2/review", headers=headers_a
            )
            check("讲义生成中 → 409", resp.status_code == 409, 409, resp.status_code)
            check(
                "409 带 code=not_ready（前端据此提示「等就绪后再审」而非「内容已更新」）",
                resp.json()["detail"].get("code") == "not_ready",
                "not_ready",
                resp.json()["detail"].get("code"),
            )

            resp = client.post(
                f"/api/custom-courses/{ids['active']}/lessons/1/review", headers=headers_b
            )
            check("他人讲义审查 → 404", resp.status_code == 404, 404, resp.status_code)

            # ---- 学习 GET 的契约不能被污染 ----
            print("\n--- 3. 学习 GET 不得被污染 ---")
            resp = client.get(f"/api/custom-courses/{ids['active']}/lessons/1", headers=headers_a)
            lesson_body = resp.json()
            check("讲义 GET → 200", resp.status_code == 200, 200, resp.status_code)
            check("讲义 GET quiz 仍无 answer", all("answer" not in q for q in lesson_body["quiz"]))
            check("讲义 GET 响应体无 ai_review", "ai_review" not in lesson_body)
            check("讲义 GET 响应体无 outline_ai_review", "outline_ai_review" not in lesson_body)
            check("讲义 GET 仍带配置投影", lesson_body.get("ai_review_available") is True)

            # ==================== 4. Day N+1 内容审查 ====================
            print("\n--- 4. Day 内容审查（POST /ai-learning/day-content/{day}/review）---")
            resp = client.post(
                f"/api/ai-learning/day-content/{TARGET_DAY}/review", headers=headers_a
            )
            check("POST 审查 Day 内容 → 200", resp.status_code == 200, 200, resp.status_code)
            check("Day 审查结论有效", resp.json()["review"]["verdict"] == "warn")

            resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_a)
            check("审阅 GET → 200", resp.status_code == 200, 200, resp.status_code)
            day_body = resp.json()
            check(
                "★ Pydantic 未吃掉 ai_review（GeneratedDayResponse 已扩展）",
                (day_body.get("ai_review") or {}).get("score") == 71,
                "已带出",
                day_body.get("ai_review"),
            )
            check("审阅 GET 带 ai_review_available", day_body.get("ai_review_available") is True)
            check("审阅 GET 带 ai_review_model_name", day_body.get("ai_review_model_name") == REVIEW_MODEL_NAME)
            check(
                "★ review 仍是复习衔接块数组（未被审查结论覆盖）",
                isinstance(day_body.get("review"), list)
                and day_body["review"][0]["title"] == "速查卡",
                "复习衔接数组",
                day_body.get("review"),
            )

            resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_b)
            check("他人审阅 → 404", resp.status_code == 404, 404, resp.status_code)

            resp = client.post(
                f"/api/ai-learning/day-content/{TARGET_DAY}/review", headers=headers_b
            )
            check("他人审查 → 404", resp.status_code == 404, 404, resp.status_code)

            resp = client.post("/api/ai-learning/day-content/6/review", headers=headers_a)
            check("无生成记录 → 404", resp.status_code == 404, 404, resp.status_code)

            resp = client.post("/api/ai-learning/day-content/7/review", headers=headers_a)
            check("Day 生成中 → 409", resp.status_code == 409, 409, resp.status_code)
            check(
                "Day 409 带 code=not_ready",
                resp.json()["detail"].get("code") == "not_ready",
                "not_ready",
                resp.json()["detail"].get("code"),
            )

            # ==================== 5. 指纹冲突（HTTP 层） ====================
            print("\n--- 5. 审查期间内容被重写 → 409 ---")

            def rewrite_day_content() -> None:
                """模拟「审查进行中点了重新生成」。"""
                db = SessionLocal()
                try:
                    row = (
                        db.query(AiLearningGeneratedDay)
                        .filter(
                            AiLearningGeneratedDay.user_id == USER_A,
                            AiLearningGeneratedDay.day == TARGET_DAY,
                        )
                        .one()
                    )
                    content = dict(row.content_json or {})
                    content["strategy"] = [{"title": "新策略", "content": "已重新生成。"}]
                    row.content_json = content
                    row.ai_review = {}
                    row.ai_review_model = ""
                    db.commit()
                finally:
                    db.close()

            install_stub(on_call=rewrite_day_content)
            resp = client.post(
                f"/api/ai-learning/day-content/{TARGET_DAY}/review", headers=headers_a
            )
            check("内容被重写 → 409", resp.status_code == 409, 409, resp.status_code)
            check(
                "409 带 code=content_changed",
                resp.json()["detail"].get("code") == "content_changed",
            )

            resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_a)
            check(
                "冲突时不写库（仍为空结论）",
                (resp.json().get("ai_review") or {}) == {},
                {},
                resp.json().get("ai_review"),
            )

            # ==================== 6. 未配置 → 503 ====================
            print("\n--- 6. 未配置 REVIEW_LLM_* → 503 / 按钮不渲染 ---")
            settings.review_llm_base_url = ""
            settings.review_llm_api_key = ""
            settings.review_llm_model_name = ""
            srv_module._review_llm = None

            for label, call in (
                (
                    "大纲",
                    lambda: client.post(
                        f"/api/custom-courses/{ids['draft']}/review-outline", headers=headers_a
                    ),
                ),
                (
                    "讲义",
                    lambda: client.post(
                        f"/api/custom-courses/{ids['active']}/lessons/1/review",
                        headers=headers_a,
                    ),
                ),
                (
                    "Day 内容",
                    lambda: client.post(
                        f"/api/ai-learning/day-content/{TARGET_DAY}/review", headers=headers_a
                    ),
                ),
            ):
                resp = call()
                check(f"未配置时{label}审查 → 503", resp.status_code == 503, 503, resp.status_code)

            resp = client.get(f"/api/custom-courses/{ids['draft']}", headers=headers_a)
            check(
                "未配置时详情 available=false（前端隐藏按钮）",
                resp.json().get("ai_review_available") is False,
            )
            check("未配置时模型名为空串", resp.json().get("ai_review_model_name") == "")

            resp = client.get(f"/api/ai-learning/day-content/{TARGET_DAY}", headers=headers_a)
            check(
                "未配置时 Day 审阅 available=false",
                resp.json().get("ai_review_available") is False,
            )

            resp = client.get(
                f"/api/custom-courses/{ids['active']}/lessons/1/ai-review", headers=headers_a
            )
            check("未配置时只读接口仍 200（结论还在）", resp.status_code == 200, 200, resp.status_code)
            check(
                "未配置时只读接口 available=false",
                resp.json().get("ai_review_available") is False,
            )
    finally:
        srv_module._review_llm = None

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
