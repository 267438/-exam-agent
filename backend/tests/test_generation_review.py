"""
生成内容 AI 审查（CHG-026）回归测试。

三部分：

| 部分 | 覆盖 |
|---|---|
| 纯函数 | ``normalize_review`` 的归一/丢弃/一致性修正；``content_fingerprint`` 的键序无关性 |
| 客户端契约 | 审查客户端用**独立厂商配置**（不是主模型）；空串不回落；审查路径**不调用** ``complete_json``；审查时钟常量与前端同值 |
| 数据库副本 | 未配置 503 / 他人 404 / 非 draft 409 / 指纹变化 409 且不落库；大纲与讲义的内容重写清空审查列；``restart_generated`` 清 ``ai_*`` 但**保留**人工 ``reviewed_at``；``set_generated_failed`` / ``save_generated_content`` 清 ``ai_*``；Day 内容审查 409 前置；大纲/讲义审查注入资料索引或块标题（不含全文） |

⚠️ 全程**不调用真实审查模型**（用桩替换 ``generation_review_service._review_llm``），
也**不触碰** backend/exam_agent.db（在副本上跑）。

运行：
    cd backend && python tests/test_generation_review.py
"""

from __future__ import annotations

import inspect
import json
import os
import re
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

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_generation_review_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "generation-review-test-secret")

from app.core.config import settings  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()
from app.models import User  # noqa: E402
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_ACTIVE,
    STATUS_FAILED,
    STATUS_GENERATING,
    STATUS_PENDING_REVIEW,
    AiLearningGeneratedDay,
)
from app.models.custom_course import (  # noqa: E402
    CustomCourse,
    CustomCourseChunk,
    CustomCourseLesson,
    CustomCourseMaterial,
)
from app.repositories.ai_learning_repository import AiLearningRepository  # noqa: E402
from app.services import custom_course_llm  # noqa: E402
from app.services import generation_review_service as srv_module  # noqa: E402
from app.services.generation_review_service import (  # noqa: E402
    generation_review_service as srv,
)
from app.services.ai_learning_service import ai_learning_service  # noqa: E402
from app.services.custom_course_service import custom_course_service  # noqa: E402
from app.services.generation_review_service import (  # noqa: E402
    REVIEW_JSON_MAX_TOKENS,
    REVIEW_REQUEST_TIMEOUT,
    REVIEW_TIMEOUT_MS,
    GenerationReviewError,
    ReviewNotConfiguredError,
    get_review_llm_service,
    review_config_projection,
)
from app.services.generation_review_validation import (  # noqa: E402
    content_fingerprint,
    normalize_review,
)
from app.services.llm_service import LLMService, llm_service  # noqa: E402
from app.services.security import hash_password  # noqa: E402

Base.metadata.create_all(bind=engine)

failures: list[str] = []

#: 审查模型的桩回复：一条 high（正确性）+ 一条 low（表述），覆盖排序与折叠
REVIEW_REPLY = {
    "verdict": "warn",
    "score": 78,
    "summary": "整体可用，但第 2 题的解析没有解释其它选项。",
    "issues": [
        {
            "severity": "high",
            "category": "correctness",
            "target": "第 2 题",
            "problem": "答案与解析不符",
            "suggestion": "改答案或改解析",
        },
        {
            "severity": "low",
            "category": "clarity",
            "target": "Day 1",
            "problem": "标题太泛",
            "suggestion": "",
        },
    ],
}

USER_A = "genreview_a"
USER_B = "genreview_b"

#: 测试期间使用的独立审查模型配置
REVIEW_BASE_URL = "https://review.vendor.example/v1"
REVIEW_API_KEY = "review-test-key"
REVIEW_MODEL_NAME = "review-vendor-model-x"


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


# ==================== 桩与夹具 ====================


class StubReviewLLM:
    """审查模型桩：记录调用；可在「模型调用期间」触发并发改写。"""

    def __init__(self, reply: dict | None = None, on_call=None) -> None:
        self.reply = reply if reply is not None else REVIEW_REPLY
        self.on_call = on_call
        self.calls: list[dict] = []

    def chat_completion(self, messages, **kwargs) -> str:
        """记录请求并返回固定 JSON（模拟上游 chat.completions）。"""
        self.calls.append({"messages": messages, "kwargs": kwargs})
        if self.on_call:
            self.on_call()
        return json.dumps(self.reply, ensure_ascii=False)


def use_stub(reply: dict | None = None, on_call=None) -> StubReviewLLM:
    """把审查客户端替换成桩（绕过真实厂商配置与网络）。"""
    stub = StubReviewLLM(reply, on_call)
    srv_module._review_llm = stub
    return stub


def configure_review_settings() -> tuple[str, str, str]:
    """写入独立审查模型配置，返回原值以便恢复。"""
    original = (
        settings.review_llm_base_url,
        settings.review_llm_api_key,
        settings.review_llm_model_name,
    )
    settings.review_llm_base_url = REVIEW_BASE_URL
    settings.review_llm_api_key = REVIEW_API_KEY
    settings.review_llm_model_name = REVIEW_MODEL_NAME
    return original


def outline_payload(total_days: int = 3) -> dict:
    """结构合法的大纲。"""
    return {
        "title": "测试课程",
        "total_days": total_days,
        "days": [
            {
                "day": i,
                "title": f"Day {i} 主题",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, total_days + 1)
        ],
        "assumptions": [],
        "follow_up_question": "",
    }


def make_course(db, user_id: str = USER_A, status: str = "draft") -> CustomCourse:
    """插入一门自定义课程。"""
    course = CustomCourse(
        user_id=user_id,
        topic="测试主题",
        title="测试课程",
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
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


def make_lesson(db, course: CustomCourse, day: int = 1, status: str = "ready"):
    """插入一条讲义行。"""
    row = CustomCourseLesson(
        course_id=course.id,
        user_id=course.user_id,
        day=day,
        status=status,
        lesson_markdown="## 今日目标\n测试正文。",
        knowledge_points=["要点一"],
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
        generating_started_at=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def generated_content() -> dict:
    """按需生成内容的 ``content_json``（结构对齐归一化后的形状）。"""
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
    """小测题目（含答案与解析）。"""
    return [
        {
            "question": f"题干 {i}",
            "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
            "answer": "A",
            "explanation": "解析",
        }
        for i in range(1, 4)
    ]


def make_generated_day(
    db,
    user_id: str = USER_A,
    day: int = 5,
    status: str = STATUS_PENDING_REVIEW,
    reviewed_at: datetime | None = None,
) -> AiLearningGeneratedDay:
    """插入一条按需生成记录。"""
    row = AiLearningGeneratedDay(
        user_id=user_id,
        day=day,
        status=status,
        topic="RAG 基础",
        stage="阶段二",
        difficulty="★★☆",
        content_json=generated_content(),
        quiz=generated_quiz(),
        raw_llm_output="{}",
        error_message="",
        reviewed_at=reviewed_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def seed_users(db) -> None:
    """建两个测试账号（隔离断言需要）。"""
    for name in (USER_A, USER_B):
        if db.query(User).filter(User.id == name).one_or_none() is None:
            db.add(User(id=name, display_name=name, password_hash=hash_password("pw12345678")))
    db.commit()


# ==================== 1) 纯函数 ====================


def test_normalize_review() -> None:
    """``normalize_review`` 的归一、丢弃与一致性修正。"""
    print("1) normalize_review")

    ok = normalize_review(REVIEW_REPLY)
    check("合法输入原样保留判定与分值", (ok["verdict"], ok["score"]) == ("warn", 78))
    check("问题条数保留", len(ok["issues"]) == 2, 2, len(ok["issues"]))

    missing_summary = normalize_review({"verdict": "pass", "issues": []})
    check("缺 summary → 占位", missing_summary["summary"] == "（无总评）")
    check("缺 score → 0", missing_summary["score"] == 0, 0, missing_summary["score"])

    bad_enum = normalize_review(
        {
            "verdict": "great",  # 非法 → warn（宁可报可疑，不报通过）
            "score": 50,
            "summary": "s",
            "issues": [
                {"severity": "fatal", "category": "style", "target": "t", "problem": "p"}
            ],
        }
    )
    check("非法 verdict → warn", bad_enum["verdict"] == "warn", "warn", bad_enum["verdict"])
    check("非法 severity → medium", bad_enum["issues"][0]["severity"] == "medium")
    check("非法 category → consistency", bad_enum["issues"][0]["category"] == "consistency")

    clamped = normalize_review({"verdict": "pass", "score": 150, "issues": []})
    check("score 上越界钳制到 100", clamped["score"] == 100, 100, clamped["score"])
    check(
        "score 下越界钳制到 0",
        normalize_review({"verdict": "pass", "score": -5})["score"] == 0,
    )
    check(
        'score 支持字符串数字（"82" → 82）',
        normalize_review({"verdict": "pass", "score": "82"})["score"] == 82,
    )
    check(
        "score 非数字 → 0",
        normalize_review({"verdict": "pass", "score": "很好"})["score"] == 0,
    )

    many = normalize_review(
        {
            "verdict": "warn",
            "issues": [
                {"severity": "low", "target": f"t{i}", "problem": "p"} for i in range(25)
            ],
        }
    )
    check("issues 超过 10 条被截断", len(many["issues"]) == 10, 10, len(many["issues"]))

    dropped = normalize_review(
        {
            "verdict": "warn",
            "issues": [
                {"severity": "high", "target": "", "problem": "无定位"},
                {"severity": "high", "target": "t", "problem": ""},
                {"severity": "high", "target": "t", "problem": "有效"},
            ],
        }
    )
    check("缺 target / problem 的条目被丢弃", len(dropped["issues"]) == 1, 1, len(dropped["issues"]))

    check(
        "无有效 issue 的 fail → warn（丢弃之后再修正）",
        normalize_review(
            {
                "verdict": "fail",
                "issues": [{"severity": "high", "target": "", "problem": "x"}],
            }
        )["verdict"]
        == "warn",
    )
    check(
        "含 high 的 pass → warn",
        normalize_review(
            {
                "verdict": "pass",
                "issues": [{"severity": "high", "target": "t", "problem": "p"}],
            }
        )["verdict"]
        == "warn",
    )
    check(
        "真有 issue 的 fail 保持 fail",
        normalize_review(
            {
                "verdict": "fail",
                "issues": [{"severity": "high", "target": "t", "problem": "p"}],
            }
        )["verdict"]
        == "fail",
    )

    for bad, label in (
        ("不是 dict", "非 dict"),
        ({"error": "JSON 解析失败"}, "含 error 键"),
    ):
        try:
            normalize_review(bad)  # type: ignore[arg-type]
            check(f"{label} 必须抛 ValueError", False, "ValueError", "未抛错")
        except ValueError:
            check(f"{label} 必须抛 ValueError", True)


def test_content_fingerprint() -> None:
    """``content_fingerprint`` 的稳定性与敏感性。"""
    print("2) content_fingerprint")

    a = {"lesson_markdown": "正文", "quiz": [{"answer": "A", "question": "q"}]}
    b = {"quiz": [{"question": "q", "answer": "A"}], "lesson_markdown": "正文"}
    check("键序无关（canonical JSON）", content_fingerprint(a) == content_fingerprint(b))
    check(
        "内容一变哈希就变",
        content_fingerprint(a) != content_fingerprint({**a, "lesson_markdown": "正文!"}),
    )
    check("中文不影响稳定性", len(content_fingerprint(a)) == 64, 64, len(content_fingerprint(a)))


# ==================== 2) 客户端契约 ====================


def test_review_client_contract() -> None:
    """审查客户端必须是独立厂商配置，且不得复用主模型与 complete_json。"""
    print("3) 审查客户端契约（独立厂商）")

    original = configure_review_settings()
    srv_module._review_llm = None  # 清缓存，让惰性构造真正跑一次
    try:
        client = get_review_llm_service()
        check("审查客户端不是主模型单例", client is not llm_service)
        check(
            "base_url 用 REVIEW_LLM_BASE_URL",
            str(client._client.base_url).startswith(REVIEW_BASE_URL),
            REVIEW_BASE_URL,
            str(client._client.base_url),
        )
        check("model 用 REVIEW_LLM_MODEL_NAME", client._model == REVIEW_MODEL_NAME, REVIEW_MODEL_NAME, client._model)
        check("api_key 用 REVIEW_LLM_API_KEY", client._client.api_key == REVIEW_API_KEY)
        check(
            "审查 read 超时为 REVIEW_REQUEST_TIMEOUT.read（实测标定 120s）",
            client._client.timeout.read == REVIEW_REQUEST_TIMEOUT.read == 120.0,
            120.0,
            client._client.timeout.read,
        )
        check(
            "主模型单例未被改动",
            llm_service._model == settings.llm_model_name,
            settings.llm_model_name,
            llm_service._model,
        )

        # ★ 「or 回落」回归：空串是 falsy，若实现写成
        # `model_name or settings.llm_model_name` 就会被静默替换成主模型名。
        empty = LLMService(api_key="test-key", model_name="")
        check("空串 model_name 不回落主模型名", empty._model == "", "", empty._model)
        llm_source = open(inspect.getsourcefile(LLMService), encoding="utf-8").read()
        check(
            "__init__ 用 `is None` 而非 `or` 判断覆盖参数",
            "is None else" in llm_source and "api_key or" not in llm_source,
            "is None else",
            "出现回落写法",
        )

        # 空串密钥更狠：既不会被静默替换成主密钥，也会被
        # ensure_review_configured 拦成 503，绝不会真的打到主模型上。
        settings.review_llm_api_key = ""
        srv_module._review_llm = None
        try:
            get_review_llm_service()
            check(
                "空串 REVIEW_LLM_API_KEY → 503（不回落主密钥）",
                False,
                "ReviewNotConfiguredError",
                "未抛错",
            )
        except ReviewNotConfiguredError:
            check("空串 REVIEW_LLM_API_KEY → 503（不回落主密钥）", True)
        finally:
            settings.review_llm_api_key = REVIEW_API_KEY
            srv_module._review_llm = None
    finally:
        srv_module._review_llm = None
        (
            settings.review_llm_base_url,
            settings.review_llm_api_key,
            settings.review_llm_model_name,
        ) = original

    print("4) 审查时钟与跨端常量（2026-09-16 按实测标定）")
    check("REVIEW_JSON_MAX_TOKENS = 16384", REVIEW_JSON_MAX_TOKENS == 16384)
    check("REVIEW_REQUEST_TIMEOUT.read = 120s", REVIEW_REQUEST_TIMEOUT.read == 120.0)
    check("REVIEW_TIMEOUT_MS = 300_000", REVIEW_TIMEOUT_MS == 300_000)
    check(
        "★ 审查客户端 max_retries=0（关掉 SDK 隐藏重试，否则双倍计费 + 耗时翻倍）",
        get_review_llm_service()._client.max_retries == 0,
        0,
        get_review_llm_service()._client.max_retries,
    )
    check(
        "主模型单例仍是 SDK 默认重试次数（既有链路零变化）",
        llm_service._client.max_retries == 2,
        2,
        llm_service._client.max_retries,
    )

    frontend = os.path.join(BACKEND_DIR, "..", "frontend")
    for rel in (
        os.path.join("services", "aiLearningService.ts"),
        os.path.join("services", "customCourseService.ts"),
        os.path.join("app", "api", "proxy", "[...path]", "route.ts"),
    ):
        path = os.path.join(frontend, rel)
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            check(f"前端 {rel} 可读", False, "可读", "读不到")
            continue
        check(
            f"{rel} 超时常量与后端同值（300_000）",
            bool(re.search(r"300_000", text)),
            "300_000",
            "未找到",
        )

    print("5) 审查路径不得回到 complete_json")
    source = open(srv_module.__file__, encoding="utf-8").read()
    check(
        "源码中不存在 complete_json( 调用",
        "complete_json(" not in source,
        "无调用",
        "存在调用",
    )

    original_complete = custom_course_llm.complete_json
    custom_course_llm.complete_json = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("审查路径不得调用 complete_json")
    )
    try:
        db = SessionLocal()
        try:
            configure_review_settings()
            use_stub()
            course = make_course(db)
            srv.review_outline(db, USER_A, course.id)
            check("毒化 complete_json 后审查仍可完成", True)
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        check("毒化 complete_json 后审查仍可完成", False, "成功", repr(e))
    finally:
        custom_course_llm.complete_json = original_complete


# ==================== 3) 数据库副本 ====================


def test_outline_review(db) -> None:
    """大纲审查：503 / 404 / 409 / 正常写入。"""
    print("6) 大纲审查")

    # --- 未配置 → 503 ---
    configure_review_settings()
    srv_module._review_llm = None
    saved = (
        settings.review_llm_base_url,
        settings.review_llm_api_key,
        settings.review_llm_model_name,
    )
    settings.review_llm_base_url = ""
    settings.review_llm_api_key = ""
    settings.review_llm_model_name = ""
    course = make_course(db, USER_A, "draft")
    check(
        "未配置时配置投影 available=false",
        review_config_projection() == {"ai_review_available": False, "ai_review_model_name": ""},
    )
    try:
        srv.review_outline(db, USER_A, course.id)
        check("未配置 → 503", False, "ReviewNotConfiguredError", "未抛错")
    except ReviewNotConfiguredError as e:
        check("未配置 → 503", e.status_code == 503, 503, e.status_code)
    except GenerationReviewError as e:  # noqa: BLE001
        check("未配置 → 503", False, 503, e.status_code)
    (
        settings.review_llm_base_url,
        settings.review_llm_api_key,
        settings.review_llm_model_name,
    ) = saved
    check("配置后配置投影 available=true", review_config_projection()["ai_review_available"] is True)

    # --- 他人课程 → 404 ---
    use_stub()
    try:
        srv.review_outline(db, USER_B, course.id)
        check("他人课程 → 404", False, 404, "未抛错")
    except GenerationReviewError as e:
        check("他人课程 → 404", e.status_code == 404, 404, e.status_code)

    # --- 非 draft → 409 ---
    course.status = "active"
    db.commit()
    try:
        srv.review_outline(db, USER_A, course.id)
        check("非 draft 大纲 → 409", False, 409, "未抛错")
    except GenerationReviewError as e:
        check("非 draft 大纲 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "not_draft"', e.code == "not_draft", "not_draft", e.code)

    # --- 正常写入 ---
    course.status = "draft"
    db.commit()
    stub = use_stub()
    result = srv.review_outline(db, USER_A, course.id)
    check("返回归一化结论", result["review"]["verdict"] == "warn", "warn", result["review"]["verdict"])
    check("返回审查模型名", result["model"] == REVIEW_MODEL_NAME, REVIEW_MODEL_NAME, result["model"])
    check("请求带 JSON 模式", stub.calls[0]["kwargs"].get("json_mode") is True)
    check(
        "请求带 REVIEW_JSON_MAX_TOKENS",
        stub.calls[0]["kwargs"].get("max_tokens") == REVIEW_JSON_MAX_TOKENS,
        REVIEW_JSON_MAX_TOKENS,
        stub.calls[0]["kwargs"].get("max_tokens"),
    )
    check("请求 temperature=0.2", stub.calls[0]["kwargs"].get("temperature") == 0.2)

    db.expire_all()
    row = db.query(CustomCourse).filter(CustomCourse.id == course.id).one()
    check("结论已落库", (row.outline_ai_review or {}).get("verdict") == "warn")
    check("审查时刻已落库", row.outline_ai_reviewed_at is not None)
    check("审查模型名已落库", row.outline_ai_review_model == REVIEW_MODEL_NAME)

    # --- 指纹变化 → 409 且不落库 ---
    def rewrite_outline() -> None:
        """模拟「审查进行中点了重新生成大纲」（另一个会话提交）。"""
        other = SessionLocal()
        try:
            target = other.query(CustomCourse).filter(CustomCourse.id == course.id).one()
            changed = outline_payload()
            changed["days"][0]["objectives"] = ["被重新生成后的新目标"]
            target.outline = changed
            # regenerate_outline 的实际行为：换大纲的同时清空旧结论
            target.outline_ai_review = {}
            target.outline_ai_reviewed_at = None
            target.outline_ai_review_model = ""
            other.commit()
        finally:
            other.close()

    use_stub(on_call=rewrite_outline)
    try:
        srv.review_outline(db, USER_A, course.id)
        check("审查期间大纲被重写 → 409", False, 409, "未抛错")
    except GenerationReviewError as e:
        check("审查期间大纲被重写 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "content_changed"', e.code == "content_changed", "content_changed", e.code)

    db.expire_all()
    row = db.query(CustomCourse).filter(CustomCourse.id == course.id).one()
    check(
        "指纹冲突时不落库（结论未写到新大纲上）",
        (row.outline_ai_review or {}) == {},
        {},
        row.outline_ai_review,
    )

    # --- 重新生成大纲清空旧结论 ---
    db.expire_all()
    row = db.query(CustomCourse).filter(CustomCourse.id == course.id).one()
    row.outline = outline_payload()
    db.commit()
    use_stub()
    srv.review_outline(db, USER_A, course.id)

    original_complete = custom_course_llm.complete_json
    custom_course_llm.complete_json = lambda *a, **k: {
        "title": "重写后的课程",
        "total_days": 3,
        "days": [
            {"day": i, "title": f"新 Day {i}", "objectives": [f"新目标 {i}"], "estimated_minutes": 30}
            for i in range(1, 4)
        ],
        "assumptions": [],
        "follow_up_question": "",
    }
    try:
        custom_course_service.regenerate_outline(db, USER_A, course.id)
    finally:
        custom_course_llm.complete_json = original_complete

    db.expire_all()
    row = db.query(CustomCourse).filter(CustomCourse.id == course.id).one()
    check("重新生成大纲后结论被清空", (row.outline_ai_review or {}) == {}, {}, row.outline_ai_review)
    check("重新生成大纲后审查时刻被清空", row.outline_ai_reviewed_at is None)
    check("重新生成大纲后模型名被清空", (row.outline_ai_review_model or "") == "")


def test_lesson_review(db) -> None:
    """讲义审查：404 / 409 / 正常写入 / 进入 generating 即清空。"""
    print("7) 讲义审查")

    configure_review_settings()
    use_stub()
    course = make_course(db, USER_A, "active")

    # 无讲义行 / 越界 → 404
    for day, label in ((2, "无讲义行"), (99, "天越界")):
        try:
            srv.review_lesson(db, USER_A, course.id, day)
            check(f"{label} → 404", False, 404, "未抛错")
        except GenerationReviewError as e:
            check(f"{label} → 404", e.status_code == 404, 404, e.status_code)

    # 未就绪 → 409
    lesson = make_lesson(db, course, day=1, status="generating")
    try:
        srv.review_lesson(db, USER_A, course.id, 1)
        check("讲义未就绪 → 409", False, 409, "未抛错")
    except GenerationReviewError as e:
        check("讲义未就绪 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "not_ready"', e.code == "not_ready", "not_ready", e.code)

    # ★ 未审查时只读接口必须给空结论（前端「有没有审过」只看 reviewed_at）
    before = srv.get_lesson_review(db, USER_A, course.id, 1)
    check("未审查时只读接口 review 为 {}", before["review"] == {}, {}, before["review"])
    check("未审查时只读接口 reviewed_at 为空", before["reviewed_at"] == "")
    check("未审查时只读接口 model 为空", before["model"] == "")

    # 正常写入
    lesson.status = "ready"
    db.commit()
    result = srv.review_lesson(db, USER_A, course.id, 1)
    check("讲义审查返回结论", result["review"]["verdict"] == "warn")

    db.expire_all()
    row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == lesson.id).one()
    check("讲义结论已落库", (row.ai_review or {}).get("score") == 78)
    check("讲义审查时刻已落库", row.ai_reviewed_at is not None)
    check("讲义审查模型名已落库", row.ai_review_model == REVIEW_MODEL_NAME)

    # 只读接口能读回（质检面板刷新路径）
    detail = srv.get_lesson_review(db, USER_A, course.id, 1)
    check("只读接口读回结论", (detail["review"] or {}).get("verdict") == "warn")
    check("只读接口带配置投影", detail["ai_review_available"] is True)
    check("只读接口带模型名", detail["ai_review_model_name"] == REVIEW_MODEL_NAME)
    try:
        srv.get_lesson_review(db, USER_B, course.id, 1)
        check("只读接口他人 → 404", False, 404, "未抛错")
    except GenerationReviewError as e:
        check("只读接口他人 → 404", e.status_code == 404, 404, e.status_code)

    # ★ 讲义重新生成（failed 重试）时，进入 generating 即清空旧结论
    lesson_row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == lesson.id).one()
    lesson_row.status = "failed"
    lesson_row.ai_review = {"verdict": "pass", "score": 99, "summary": "旧结论", "issues": []}
    lesson_row.ai_reviewed_at = datetime.utcnow()
    lesson_row.ai_review_model = "old-model"
    db.commit()

    original_complete = custom_course_llm.complete_json
    custom_course_llm.complete_json = lambda *a, **k: {
        "lesson_markdown": "## 今日目标\n重写后的正文。",
        "knowledge_points": ["新要点"],
        "quiz": [
            {
                "question": f"题干 {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": "B",
                "explanation": "解析",
            }
            for i in range(1, 4)
        ],
        "quiz_spares": [
            {
                "question": f"备用题干 {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": "B",
                "explanation": "解析",
            }
            for i in range(1, 4)
        ],
    }
    try:
        view = custom_course_service.get_or_create_lesson(db, USER_A, course.id, 1)
    finally:
        custom_course_llm.complete_json = original_complete

    check("重新生成讲义后状态回到 ready", view["status"] == "ready", "ready", view["status"])
    db.expire_all()
    row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == lesson.id).one()
    check("讲义被重写后结论被清空", (row.ai_review or {}) == {}, {}, row.ai_review)
    check("讲义被重写后审查时刻被清空", row.ai_reviewed_at is None)
    check("讲义被重写后模型名被清空", (row.ai_review_model or "") == "")
    check("学习视图仍不含 ai_review", "ai_review" not in view)
    check("学习视图的 quiz 仍无 answer", all("answer" not in q for q in view["quiz"]))
    check("学习视图带配置投影", view["ai_review_available"] is True)


def test_day_content_review(db) -> None:
    """Day 内容审查：404 / 409 / 正常写入 / 指纹保护。"""
    print("8) Day 内容审查")

    configure_review_settings()
    use_stub()
    repo = AiLearningRepository(db)

    try:
        srv.review_day_content(db, USER_A, 9)
        check("无生成记录 → 404", False, 404, "未抛错")
    except GenerationReviewError as e:
        check("无生成记录 → 404", e.status_code == 404, 404, e.status_code)

    for status in (STATUS_GENERATING, STATUS_FAILED):
        row = repo.get_generated_day(USER_A, 9)
        if row is not None:
            db.delete(row)
            db.commit()
        make_generated_day(db, USER_A, 9, status)
        try:
            srv.review_day_content(db, USER_A, 9)
            check(f"status={status} → 409", False, 409, "未抛错")
        except GenerationReviewError as e:
            check(f"status={status} → 409", e.status_code == 409, 409, e.status_code)

    db.query(AiLearningGeneratedDay).filter(
        AiLearningGeneratedDay.user_id == USER_A,
        AiLearningGeneratedDay.day == 9,
    ).delete()
    db.commit()

    make_generated_day(db, USER_A, 9, STATUS_PENDING_REVIEW)
    result = srv.review_day_content(db, USER_A, 9)
    check("待审内容可审", result["review"]["verdict"] == "warn")

    db.expire_all()
    row = repo.get_generated_day(USER_A, 9)
    check("Day 结论已落库", (row.ai_review or {}).get("score") == 78)
    check("Day 审查时刻已落库", row.ai_reviewed_at is not None)
    check("Day 审查模型名已落库", row.ai_review_model == REVIEW_MODEL_NAME)
    check("Day 审查不改人工 reviewed_at", row.reviewed_at is None)

    # 指纹变化 → 409 且不落库
    def rewrite_content() -> None:
        """模拟「审查进行中点了重新生成」。"""
        other = SessionLocal()
        try:
            target = other.query(AiLearningGeneratedDay).filter(
                AiLearningGeneratedDay.user_id == USER_A,
                AiLearningGeneratedDay.day == 9,
            ).one()
            content = dict(target.content_json or {})
            content["strategy"] = [{"title": "新策略", "content": "已重新生成。"}]
            target.content_json = content
            target.ai_review = {}
            target.ai_review_model = ""
            other.commit()
        finally:
            other.close()

    use_stub(on_call=rewrite_content)
    try:
        srv.review_day_content(db, USER_A, 9)
        check("审查期间内容被重写 → 409", False, 409, "未抛错")
    except GenerationReviewError as e:
        check("审查期间内容被重写 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "content_changed"', e.code == "content_changed", "content_changed", e.code)

    db.expire_all()
    row = repo.get_generated_day(USER_A, 9)
    check("指纹冲突时不落库", (row.ai_review or {}) == {}, {}, row.ai_review)

    # ★ restart_generated 清 ai_*，但保留人工 reviewed_at
    marked_at = datetime(2026, 9, 1, 12, 0, 0)
    row.status = STATUS_PENDING_REVIEW
    db.commit()
    use_stub()
    srv.review_day_content(db, USER_A, 9)
    repo.set_generated_active(USER_A, 9, reviewed_at=marked_at)
    db.expire_all()
    row = repo.get_generated_day(USER_A, 9)
    check("审查通过后状态为 active", row.status == STATUS_ACTIVE)
    check("人工审核时刻已写入", row.reviewed_at is not None)

    repo.restart_generated(USER_A, 9)
    db.expire_all()
    row = repo.get_generated_day(USER_A, 9)
    check("restart 后 ai_review 被清空", (row.ai_review or {}) == {}, {}, row.ai_review)
    check("restart 后 ai_reviewed_at 被清空", row.ai_reviewed_at is None)
    check("restart 后 ai_review_model 被清空", (row.ai_review_model or "") == "")
    check(
        "restart **不动**人工 reviewed_at",
        row.reviewed_at is not None,
        "保留",
        row.reviewed_at,
    )
    check("restart 后状态回到 generating", row.status == STATUS_GENERATING)

    # ★ save_generated_content / set_generated_failed 也清 ai_*
    repo.set_generated_review(USER_A, 9, REVIEW_REPLY, REVIEW_MODEL_NAME)
    repo.save_generated_content(USER_A, 9, content_json={"review": []}, quiz=[], raw_llm_output="x")
    db.expire_all()
    row = repo.get_generated_day(USER_A, 9)
    check("写入新稿后 ai_review 被清空", (row.ai_review or {}) == {})
    check("写入新稿后 ai_review_model 被清空", (row.ai_review_model or "") == "")

    repo.set_generated_review(USER_A, 9, REVIEW_REPLY, REVIEW_MODEL_NAME)
    repo.set_generated_failed(USER_A, 9, "LLM 抖动")
    db.expire_all()
    row = repo.get_generated_day(USER_A, 9)
    check("标记失败后 ai_review 被清空", (row.ai_review or {}) == {})
    check("标记失败后 ai_review_model 被清空", (row.ai_review_model or "") == "")

    # ★ 详情视图带得出 ai_review 字段（Pydantic 层由 HTTP 脚本验证）
    repo.save_generated_content(
        USER_A, 9, content_json=generated_content(), quiz=generated_quiz(), raw_llm_output="x"
    )
    repo.set_generated_review(USER_A, 9, REVIEW_REPLY, REVIEW_MODEL_NAME)
    view = ai_learning_service.get_generated_day(db, USER_A, 9)
    check("审阅视图带 ai_review", (view["ai_review"] or {}).get("verdict") == "warn")
    check("审阅视图带 ai_review_available", view["ai_review_available"] is True)
    check(
        "审阅视图的 review 仍是复习衔接块数组（未被审查结论覆盖）",
        isinstance(view["review"], list) and view["review"][0]["title"] == "速查卡",
        "list",
        type(view["review"]).__name__,
    )


def _system_prompt(stub: StubReviewLLM) -> str:
    """取出最近一次审查请求的 system 内容。"""
    messages = stub.calls[-1]["messages"]
    return str(messages[0].get("content") or "")


def test_review_injects_material_map(db) -> None:
    """审查注入资料索引/块标题，不注入块全文；llm 模式给占位。"""
    print("9) 审查注入资料地图（索引/标题，不含全文）")
    configure_review_settings()

    llm_course = make_course(db, USER_A, "draft")
    stub = use_stub()
    srv.review_outline(db, USER_A, llm_course.id)
    llm_sys = _system_prompt(stub)
    check("llm 模式大纲审查注入占位", "（无资料）" in llm_sys)
    check("llm 模式不注入块全文标记", "本段绝不应出现的资料原文" not in llm_sys)

    mat_course = make_course(db, USER_A, "draft")
    mat_course.source_mode = "materials"
    secret = "本段绝不应出现的资料原文XYZ"
    body = ("预览可见前缀。" * 20) + secret
    material = CustomCourseMaterial(
        course_id=mat_course.id,
        user_id=USER_A,
        name="宪法讲义",
        content=body,
        char_count=len(body),
    )
    db.add(material)
    db.flush()
    outline = outline_payload()
    outline["days"][0]["material_refs"] = [f"material:{material.id}:1"]
    mat_course.outline = outline
    db.add(
        CustomCourseChunk(
            course_id=mat_course.id,
            user_id=USER_A,
            origin="material",
            day=None,
            section_type="material",
            seq=1,
            title="宪法基本原则",
            content=body,
            anchor=f"material:{material.id}:1",
            char_count=len(body),
        )
    )
    db.commit()

    stub = use_stub()
    srv.review_outline(db, USER_A, mat_course.id)
    outline_sys = _system_prompt(stub)
    check(
        "大纲审查注入块锚点",
        f"[material:{material.id}:1]" in outline_sys,
    )
    check("大纲审查注入块标题", "宪法基本原则" in outline_sys)
    check("大纲审查不注入块全文", secret not in outline_sys)

    mat_course.status = "active"
    db.commit()
    make_lesson(db, mat_course, day=1, status="ready")
    stub = use_stub()
    srv.review_lesson(db, USER_A, mat_course.id, 1)
    lesson_sys = _system_prompt(stub)
    check(
        "讲义审查注入本天 refs 标题",
        f"[material:{material.id}:1] 宪法基本原则" in lesson_sys,
    )
    check("讲义审查不注入块全文", secret not in lesson_sys)


def main() -> int:
    """跑完全部断言并汇总。"""
    configure_review_settings()
    db = SessionLocal()
    try:
        seed_users(db)
    finally:
        db.close()

    test_normalize_review()
    test_content_fingerprint()
    test_review_client_contract()

    db = SessionLocal()
    try:
        # 供 get_or_create_lesson 的进度推导使用（Day 1 视为可学）
        test_outline_review(db)
        test_lesson_review(db)
        test_day_content_review(db)
        test_review_injects_material_map(db)
    finally:
        db.close()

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
