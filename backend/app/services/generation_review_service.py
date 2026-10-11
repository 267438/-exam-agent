"""
生成内容 AI 审查服务：让**第二家模型**对 LLM 生成物做语义质量审查。

**为什么放在 services 而不是 agents**：本仓库的 Agent 不直接接触数据库
（AGENTS.md 规则 10），而审查要「取生成物 → 调模型 → 条件写回」，
必然要持 ``db`` 走 repository。同时刻意避开三个已占用的名字：
``ReviewAgent``（错题复盘）、``pending_review``（人工审核状态）、
``GeneratedDay.review``（复习衔接块）。

**能力边界（必须写进 UI，不能只写在这里）**：审查模型也是 LLM，
它**不执行代码**。materials 模式下只会看到资料**块标题索引**（不是全文），
因此可以对照主题覆盖，**不能**声称已核对原文遣词。
「第 2 题答案应为 C」只是另一家模型的判断，**不是标准答案**。
异源只能降低、不能消灭误报与漏报，因此结论**仅建议**：不门控、不自动重生成。

核心流程（三个目标共用）：

   取生成物（非本人 / 不存在 → 404；状态不符 → 409）
     → 记下内容指纹
     → 组装输入（含小测答案，否则审不了正确性）
     → 调审查模型（**独立厂商**，严禁走主模型）
     → normalize_review（不合法 → 502，不落库）
     → 重读库、重算指纹（不一致 → 409，不落库）
     → 写回 ai_review / ai_reviewed_at / ai_review_model

★ **禁止**调用 ``custom_course_llm.complete_json``：它写死模块级 ``llm_service``
单例，审查会打到**生成用的主模型**上，变成「自己审自己」还多花一次钱。

★ 本模块**不参与**生成状态机：不把行打成 ``generating``，不读不写接管逻辑，
不改 ``GENERATING_TIMEOUT_SECONDS`` / ``JSON_MAX_TOKENS`` / ``REQUEST_TIMEOUT``
那套生成时钟（ADR D23）。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from httpx import Timeout
from sqlalchemy.orm import Session
from app.services.generation_concurrency import release
from app.models.custom_course import CustomCourse, CustomCourseLesson
from app.models.ai_learning_generated_day import AiLearningGeneratedDay

from app.core.config import settings
from app.core.usage_context import QuotaExceededError, UsageAccountingError
from app.models.ai_learning_generated_day import STATUS_ACTIVE, STATUS_PENDING_REVIEW
from app.prompts.generation_review_prompt import (
    DAY_CONTENT_REVIEW_PROMPT,
    LESSON_REVIEW_PROMPT,
    OUTLINE_REVIEW_PROMPT,
)
from app.repositories.ai_learning_repository import AiLearningRepository
from app.services.learning_contract import day_contract
from app.repositories.custom_course_repository import CustomCourseRepository
from app.services.custom_course_constants import (
    DEFAULT_DAILY_MINUTES,
    LESSON_READY,
    STATUS_DRAFT,
)
from app.services.custom_course_llm import render
from app.services.custom_course_material_map import build_material_index
from app.services.generation_review_validation import (
    content_fingerprint,
    normalize_review,
)
from app.services.llm_plan_helper import parse_llm_json
from app.services.llm_service import LLMService

logger = logging.getLogger(__name__)

# ==================== 审查时钟（独立四件套，改一个必须同时改四个） ====================
#
# 2026-09-16 用智谱 GLM-5.3-Flash **实测标定**（见 CHG-026「实测标定后的时钟修正」）：
#
# | 常量 | 取值 | 依据 |
# |---|---|---|
# | REVIEW_JSON_MAX_TOKENS | 16384 | reasoning token 也计入 max_tokens（该模型**强制思考、关不掉**）。
# |                        |       | 实测输出 5.4k token 时 reasoning 占 4.9k；16384 给约 3 倍余量 |
# | REVIEW_REQUEST_TIMEOUT.read | 120s | 实测单次 p100 = 60.5s（5.5k token ≈ 92 token/s），
# |                             |      | 原值 60s **正好踩线**，会被判超时 → 必须给足 |
# | 最多 LLM 次数 | 2 | JSON 模式一次 + 符合条件时文本一次（**SDK 隐藏重试已关闭**） |
# | BFF Abort / 前端 REVIEW_TIMEOUT_MS | 300_000 | 覆盖 2×120s + 网络余量；与「生成 Day」同值 |
#
# ★ **必须显式关掉 openai SDK 的自动重试**（``max_retries=0``）：实测到过一次审查
# 在网线上发了 **2** 次请求（第 1 次 60.1s 读超时 → SDK 静默重发 → 第 2 次 47.0s 成功），
# 总耗时 108.3s 且**双倍计费**。关掉之后「几次调用」完全由下面的
# ``_call_review_llm`` 策略决定，时钟才是可算的。
#
# ★ 刻意**不复用** ``llm_service.REQUEST_TIMEOUT`` 的语义：生成那套是
# read=120s × (1+重试 1) ≈ 240s 的约束，审查这套的调用次数、重试策略都不同。
# 两者**同构但不是同一套**——改这里不要去动 ADR D23 的生成时钟。

#: 审查模型单次调用的输出 token 上限（见上表：reasoning 也计入）。
REVIEW_JSON_MAX_TOKENS = 16384

#: 审查模型的 httpx 超时（read 120s）。
REVIEW_REQUEST_TIMEOUT = Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)

#: 审查客户端关闭 SDK 自动重试：重试策略只由本模块的调用策略决定。
REVIEW_MAX_RETRIES = 0

#: 前端 fetch 与 BFF 的超时（毫秒）。★ 必须与 ``frontend/services/*`` 及
#: ``app/api/proxy/[...path]/route.ts`` 里的同值常量保持一致。
REVIEW_TIMEOUT_MS = 300_000


# ==================== 错误类型 ====================


class GenerationReviewError(Exception):
    """审查业务错误。API 层统一转 ``HTTPException``（口径同自定义课程）。"""

    def __init__(self, message: str, status_code: int = 400, code: str | None = None) -> None:
        self.message = message
        self.status_code = status_code
        self.code = code
        super().__init__(message)


class ReviewNotConfiguredError(GenerationReviewError):
    """未配置独立审查模型（``REVIEW_LLM_*`` 任一为空）。

    刻意**不回落**主模型：宁可不审，也不能让用户以为在做异源交叉验证、
    实际是主模型自评。API 层转 503；前端本就不渲染按钮，用户一般碰不到。
    """

    def __init__(self, message: str = "未配置审查模型，暂不能执行 AI 审查") -> None:
        super().__init__(message, status_code=503, code="review_not_configured")


class ReviewContentChangedError(GenerationReviewError):
    """审查期间内容被重写（重新生成 / 重新写入）。**不落库**，保留上一次结论。"""

    def __init__(self) -> None:
        super().__init__(
            "内容已更新，未写入本次审查结论，请重新审查",
            status_code=409,
            code="content_changed",
        )


# ==================== 配置与客户端 ====================

#: 惰性单例：进程内复用连接池；配置缺失时**不构造**（由 ensure 抛 503）。
_review_llm: LLMService | None = None


def ensure_review_configured() -> None:
    """
    校验三项 ``REVIEW_LLM_*`` 均已配置，否则抛 ``ReviewNotConfiguredError``（503）。

    刻意**不加入** ``validate_config`` 的必填项：审查是可选增强能力，
    缺失不得阻断后端启动（否则未配置审查模型的部署直接起不来）。
    """
    missing = [
        name
        for name, value in (
            ("REVIEW_LLM_BASE_URL", settings.review_llm_base_url),
            ("REVIEW_LLM_API_KEY", settings.review_llm_api_key),
            ("REVIEW_LLM_MODEL_NAME", settings.review_llm_model_name),
        )
        if not (value or "").strip()
    ]
    if missing:
        raise ReviewNotConfiguredError(
            f"未配置审查模型（缺少 {', '.join(missing)}），暂不能执行 AI 审查"
        )


def get_review_llm_service() -> LLMService:
    """
    取审查模型客户端（惰性构造，独立厂商配置）。

    ★ 三项配置**显式传入**，靠 ``LLMService.__init__`` 的 ``is None`` 判断生效；
    绝不依赖任何形式的回落。单测会断言其 ``base_url`` / ``model`` 与主配置不同。
    """
    global _review_llm
    ensure_review_configured()
    if _review_llm is None:
        _review_llm = LLMService(
            api_key=settings.review_llm_api_key,
            base_url=settings.review_llm_base_url,
            model_name=settings.review_llm_model_name,
            timeout=REVIEW_REQUEST_TIMEOUT,
            # ★ 关掉 SDK 的隐藏重试：否则「读超时 → 静默重发」会让一次审查
            # 变成 2 次真实调用（双倍计费 + 耗时翻倍），上面那张时钟表也就不可算。
            max_retries=REVIEW_MAX_RETRIES,
        )
    return _review_llm


def review_config_projection() -> dict:
    """
    审查能力的**配置投影**（读 settings，与具体数据行无关）。

    所有相关 GET 都带上它，前端据此决定是否渲染「AI 审查」按钮——
    未配置时用户**根本看不到按钮**，而不是点下去才吃 503。
    """
    model_name = (settings.review_llm_model_name or "").strip()
    available = bool(
        (settings.review_llm_base_url or "").strip()
        and (settings.review_llm_api_key or "").strip()
        and model_name
    )
    return {
        "ai_review_available": available,
        # 未配置时返回空串：不给前端任何「看似可用」的模型名
        "ai_review_model_name": model_name if available else "",
    }


# ==================== 调用策略（审查专用，不复用 complete_json） ====================


def _is_json_mode_unsupported(exc: Exception) -> bool:
    """
    判断异常是否属于「该厂商不支持 ``response_format``」。

    ★ 只有 HTTP **400** 且错误信息明确指向 ``response_format`` / ``json_object``
    才算。401 / 403 / 402 / 429 / 5xx / 网络错误 / read 超时**一律不降级**：
    对这些错误再试一次只会加倍等待，或重复撞限流。
    """
    if getattr(exc, "status_code", None) != 400:
        return False
    text = str(exc).lower()
    return "response_format" in text or "json_object" in text or "json mode" in text


def _call_review_llm(system_prompt: str, user_prompt: str) -> dict:
    """
    调用审查模型并返回解析后的 JSON 对象。

    策略（见规格 §3.3）：
    1. 首次走 JSON 模式（``response_format=json_object``），temperature=0.2；
    2. 仅当「400 且明确不支持 response_format」或「返回空内容 / JSON 解析失败」
       才降级为**文本模式**再试一次（此时靠 ``parse_llm_json`` 容错剥围栏）；
    3. 两次都拿不到合法 dict → 502，**不落库**（保留上一次成功结论）。

    Raises:
        ReviewNotConfiguredError: 未配置审查模型（503）。
        GenerationReviewError: 调用失败或两次都解析不出 JSON（502）。
    """
    client = get_review_llm_service()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        raw = client.chat_completion(
            messages,
            temperature=0.2,
            max_tokens=REVIEW_JSON_MAX_TOKENS,
            json_mode=True,
        )
    except Exception as e:  # noqa: BLE001
        if isinstance(e, (QuotaExceededError, UsageAccountingError)):
            raise
        if _is_json_mode_unsupported(e):
            logger.warning("审查模型不支持 JSON Output，降级为文本模式重试一次")
            return _call_review_llm_text(client, messages)
        # ★ 只记异常摘要与模型名，绝不记密钥
        logger.warning(
            "审查模型调用失败（model=%s）: %s", settings.review_llm_model_name, e
        )
        raise GenerationReviewError(
            "审查模型调用失败，请稍后重试", status_code=502, code="review_failed"
        ) from e

    parsed = parse_llm_json(raw)
    if "error" in parsed:
        # JSON 模式偶发返回空 body（官方已知问题）→ 文本模式再试一次
        return _call_review_llm_text(client, messages)
    return parsed


def _call_review_llm_text(client: LLMService, messages: list[dict]) -> dict:
    """降级路径：不带 ``response_format`` 再调一次，靠 ``parse_llm_json`` 容错解析。"""
    try:
        raw = client.chat_completion(
            messages, temperature=0.2, max_tokens=REVIEW_JSON_MAX_TOKENS
        )
    except Exception as e:  # noqa: BLE001
        if isinstance(e, (QuotaExceededError, UsageAccountingError)):
            raise
        logger.warning(
            "审查模型文本模式调用失败（model=%s）: %s", settings.review_llm_model_name, e
        )
        raise GenerationReviewError(
            "审查模型调用失败，请稍后重试", status_code=502, code="review_failed"
        ) from e

    parsed = parse_llm_json(raw)
    if "error" in parsed:
        raise GenerationReviewError(
            "审查模型未返回可解析的 JSON，请重试", status_code=502, code="review_failed"
        )
    return parsed


# ==================== 服务 ====================


class GenerationReviewService:
    """生成内容 AI 审查服务（大纲 / 讲义 / Day N+1 共用）。"""

    # ---------- 公共入口 ----------

    def review_outline(self, db: Session, user_id: str, course_id: int) -> dict:
        """
        审查草稿大纲（仅 ``status == draft``）。

        Args:
            db: 数据库会话。
            user_id: 当前用户（身份只来自依赖注入）。
            course_id: 课程主键。

        Returns:
            ``{"review": {...}, "reviewed_at": iso, "model": str}``

        Raises:
            GenerationReviewError: 404 不存在 / 非本人；409 非 draft 或审查期间大纲被重写。
            ReviewNotConfiguredError: 未配置审查模型（503）。
        """
        repo = CustomCourseRepository(db)
        course = self._require_course(repo, user_id, course_id)
        if course.status != STATUS_DRAFT:
            raise GenerationReviewError(
                "课程已确认，不能审查草稿大纲", status_code=409, code="not_draft"
            )

        outline = course.outline or {}
        fingerprint = content_fingerprint(self._outline_payload(outline))

        system = render(
            OUTLINE_REVIEW_PROMPT,
            {
                "topic": course.topic or "（未提供）",
                "level": course.level or "（未提供）",
                "target_days": course.target_days
                if course.target_days is not None
                else "（未指定，由模型决定）",
                "daily_minutes": course.daily_minutes or DEFAULT_DAILY_MINUTES,
                "description": course.description or "（未提供）",
                "learner_identity": course.learner_identity or "（未提供）",
                "source_mode": course.source_mode,
                "assumptions": self._as_bullet_lines(course.assumptions),
                "outline": _pretty(self._outline_payload(outline)),
                "material_index": self._review_material_index(db, user_id, course),
            },
        )
        version = course.generation_version
        release(db)
        review = normalize_review(_call_review_llm(system, "请审查这份课程大纲。"))

        # ★ 落库前重读 + 重算指纹：审查是「先调 LLM、后落库」的长事务，
        # 期间用户可能点了「重新生成大纲」。expire_all 保证下面的读真的打到库里。
        db.expire_all()
        fresh = db.query(CustomCourse).filter(CustomCourse.id == course_id, CustomCourse.user_id == user_id).populate_existing().with_for_update().one_or_none()
        if (
            fresh is None
            or fresh.generation_version != version
            or fresh.execution_token is not None
            or fresh.status != STATUS_DRAFT
            or content_fingerprint(self._outline_payload(fresh.outline or {})) != fingerprint
        ):
            db.rollback()
            raise ReviewContentChangedError()

        reviewed_at = datetime.utcnow()
        model = (settings.review_llm_model_name or "").strip()
        fresh.outline_ai_review = review
        fresh.outline_ai_reviewed_at = reviewed_at
        fresh.outline_ai_review_model = model
        repo.save_course(fresh)
        return self._response(review, reviewed_at, model)

    def review_lesson(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> dict:
        """
        审查某天讲义与小测。

        ★ **只读生成物，绝不触发讲义生成**：讲义行不存在 → 404。
        不调用 ``get_or_create_lesson``——否则「审查」会变成「顺手生成一整天讲义」，
        既烧钱又破坏「GET/POST 只读边界」（同 CHG-023 对取课的约束）。

        Raises:
            GenerationReviewError: 404 不存在 / 非本人 / 天越界 / 无讲义行；
                409 讲义未就绪或审查期间被重写。
            ReviewNotConfiguredError: 未配置审查模型（503）。
        """
        repo = CustomCourseRepository(db)
        course = self._require_course(repo, user_id, course_id)
        total = int((course.outline or {}).get("total_days") or 0)
        if not (1 <= day <= total):
            raise GenerationReviewError("讲义不存在", status_code=404)

        row = repo.get_lesson(user_id, course_id, day)
        if row is None:
            raise GenerationReviewError("讲义不存在", status_code=404)
        if row.status != LESSON_READY:
            raise GenerationReviewError(
                f"讲义当前状态为 {row.status}，只有已就绪的讲义可以审查",
                status_code=409,
                code="not_ready",
            )

        payload = self._lesson_payload(row)
        fingerprint = content_fingerprint(payload)
        item = self._outline_day(course, day)
        lessons = (course.outline or {}).get("days") or []

        system = render(
            LESSON_REVIEW_PROMPT,
            {
                "course_topic": course.topic or "（未提供）",
                "level": course.level or "（未提供）",
                "description": course.description or "（未提供）",
                "learner_identity": course.learner_identity or "（未提供）",
                "source_mode": course.source_mode,
                "day": day,
                "day_title": item.get("title") or "（大纲未给出）",
                "objectives": "；".join(str(o) for o in (item.get("objectives") or []))
                or "（无）",
                "prev_title": self._neighbor_title(lessons, day - 1),
                "next_title": self._neighbor_title(lessons, day + 1),
                "lesson": _pretty(payload),
                "material_refs": self._review_day_material_refs(
                    db, user_id, course, day
                ),
            },
        )
        version = row.generation_version
        release(db)
        review = normalize_review(_call_review_llm(system, f"请审查第 {day} 天的讲义与小测。"))

        db.expire_all()
        fresh = db.query(CustomCourseLesson).filter(CustomCourseLesson.user_id == user_id, CustomCourseLesson.course_id == course_id, CustomCourseLesson.day == day).populate_existing().with_for_update().one_or_none()
        if (
            fresh is None
            or fresh.generation_version != version
            or fresh.execution_token is not None
            or fresh.status != LESSON_READY
            or content_fingerprint(self._lesson_payload(fresh)) != fingerprint
        ):
            db.rollback()
            raise ReviewContentChangedError()

        reviewed_at = datetime.utcnow()
        model = (settings.review_llm_model_name or "").strip()
        fresh.ai_review = review
        fresh.ai_reviewed_at = reviewed_at
        fresh.ai_review_model = model
        repo.save_lesson(fresh)
        return self._response(review, reviewed_at, model)

    def review_day_content(self, db: Session, user_id: str, day: int) -> dict:
        """
        审查「按需生成的一天课程」（``pending_review`` 或 ``active``）。

        两种状态都可审：
        - ``pending_review``：正是「人工确认生效之前先让第二家模型看一眼」的主场景；
        - ``active``：内容已生效但仍可复查（结论只覆盖当前一稿）。

        Raises:
            GenerationReviewError: 404 无生成记录；409 生成中 / 失败 / 已弃用，
                或审查期间内容被重写。
            ReviewNotConfiguredError: 未配置审查模型（503）。
        """
        repo = AiLearningRepository(db)
        row = repo.get_generated_day(user_id, day)
        if row is None:
            raise GenerationReviewError(f"Day {day} 没有生成记录", status_code=404)
        if row.status not in (STATUS_PENDING_REVIEW, STATUS_ACTIVE):
            raise GenerationReviewError(
                f"该 Day 当前状态为 {row.status}，只有待审或已生效的内容可以审查",
                status_code=409,
                code="not_ready",
            )

        payload = self._day_content_payload(row)
        fingerprint = content_fingerprint(payload)
        prev_topic, next_topic = self._neighbor_topics(db, day)

        system = render(
            DAY_CONTENT_REVIEW_PROMPT,
            {
                "day": day,
                "topic": row.topic or "（路线表未给出）",
                "stage": row.stage or "（未标注）",
                "difficulty": row.difficulty or "（未标注）",
                "prev_day": day - 1,
                "prev_topic": prev_topic or "（未标注）",
                "next_day": day + 1,
                "next_topic": next_topic or "（未标注）",
                "day_content": _pretty(payload),
                "course_contract": _pretty(day_contract(day, row.course_slug)),
            },
        )
        version = row.generation_version
        release(db)
        review = normalize_review(
            _call_review_llm(system, f"请审查第 {day} 天的课程内容与小测。")
        )

        db.expire_all()
        fresh = db.query(AiLearningGeneratedDay).filter(AiLearningGeneratedDay.user_id == user_id, AiLearningGeneratedDay.day == day).populate_existing().with_for_update().one_or_none()
        if (
            fresh is None
            or fresh.generation_version != version
            or fresh.execution_token is not None
            or fresh.status not in (STATUS_PENDING_REVIEW, STATUS_ACTIVE)
            or content_fingerprint(self._day_content_payload(fresh)) != fingerprint
        ):
            db.rollback()
            raise ReviewContentChangedError()

        model = (settings.review_llm_model_name or "").strip()
        reviewed_at = datetime.utcnow()
        repo.set_generated_review(user_id, day, review, model, reviewed_at)
        return self._response(review, reviewed_at, model)

    def get_lesson_review(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> dict:
        """
        只读取出某天讲义的审查结论（质检面板刷新专用）。

        404 规则与 ``review_lesson`` 一致（不存在 / 非本人 / 天越界 / 无讲义行），
        但**不要求**讲义 ``ready``——已就绪讲义被重新生成时结论会被清空，
        面板读到空结论即可，无需 409。
        """
        repo = CustomCourseRepository(db)
        course = self._require_course(repo, user_id, course_id)
        total = int((course.outline or {}).get("total_days") or 0)
        if not (1 <= day <= total):
            raise GenerationReviewError("讲义不存在", status_code=404)

        row = repo.get_lesson(user_id, course_id, day)
        if row is None:
            raise GenerationReviewError("讲义不存在", status_code=404)

        return {
            "review": row.ai_review or {},
            "reviewed_at": row.ai_reviewed_at.isoformat() if row.ai_reviewed_at else "",
            "model": row.ai_review_model or "",
            **review_config_projection(),
        }

    # ---------- 内部工具 ----------

    @staticmethod
    def _require_course(repo: CustomCourseRepository, user_id: str, course_id: int):
        """取属主课程；不存在 / 非属主一律 404（不返回 403，避免泄漏 ID 是否存在）。"""
        course = repo.get_course(user_id, course_id)
        if course is None:
            raise GenerationReviewError("课程不存在", status_code=404)
        return course

    @staticmethod
    def _outline_payload(outline: dict) -> dict:
        """大纲的指纹覆盖范围：title + days 摘要（不注入资料原文，也不含 assumptions）。"""
        days = outline.get("days") or []
        return {
            "title": outline.get("title") or "",
            "days": [
                {
                    "day": d.get("day"),
                    "title": d.get("title") or "",
                    "objectives": [str(o) for o in (d.get("objectives") or [])],
                    "estimated_minutes": d.get("estimated_minutes"),
                    "material_refs": [
                        str(r) for r in (d.get("material_refs") or []) if str(r or "").strip()
                    ],
                }
                for d in days
                if isinstance(d, dict)
            ],
        }

    @staticmethod
    def _lesson_payload(row) -> dict:
        """讲义的指纹覆盖范围：正文 + 知识点 + 小测（**含答案**）。"""
        return {
            "lesson_markdown": row.lesson_markdown or "",
            "knowledge_points": list(row.knowledge_points or []),
            "quiz": list(row.quiz or []),
        }

    @staticmethod
    def _day_content_payload(row) -> dict:
        """Day 内容的指纹覆盖范围：结构化正文 + 小测（**含答案**）。"""
        return {
            "content_json": row.content_json or {},
            "quiz": list(row.quiz or []),
        }

    @staticmethod
    def _outline_day(course, day: int) -> dict:
        """从大纲里取某天的条目（标题 / 目标）。"""
        for d in (course.outline or {}).get("days") or []:
            if isinstance(d, dict) and d.get("day") == day:
                return d
        return {}

    def _review_material_index(self, db: Session, user_id: str, course) -> str:
        """大纲审查用的块索引；llm 模式或无块时给占位，不注入开头节选/全文。"""
        if (course.source_mode or "") != "materials":
            return "（无资料）"
        repo = CustomCourseRepository(db)
        chunks = repo.list_chunks(user_id, course.id, section_types=("material",))
        blocks = [
            {"anchor": c.anchor, "title": c.title, "seq": c.seq, "content": c.content}
            for c in chunks
        ]
        # 审查只喂索引行（标题+短预览），不喂开头节选，以免把原文塞进审查上下文。
        text, _ = build_material_index(blocks, head_excerpt="")
        return text or "（无资料）"

    def _review_day_material_refs(
        self, db: Session, user_id: str, course, day: int
    ) -> str:
        """讲义审查只注入本天 refs 的标题行，不注入块全文（不改 REVIEW 四时钟）。"""
        item = self._outline_day(course, day)
        refs = [str(r).strip() for r in (item.get("material_refs") or []) if str(r or "").strip()]
        if not refs:
            return "（本天未指定资料块）"
        found = CustomCourseRepository(db).get_chunks_by_anchors(
            user_id, course.id, refs
        )
        by_anchor = {c.anchor: c for c in found}
        lines: list[str] = []
        for anchor in refs:
            chunk = by_anchor.get(anchor)
            title = chunk.title if chunk else "（块不存在）"
            lines.append(f"[{anchor}] {title}")
        return "\n".join(lines)

    @staticmethod
    def _neighbor_title(lessons: list, day: int) -> str:
        """取大纲里相邻某天的标题（用于「是否提前讲后续日」的判断）。"""
        for d in lessons:
            if isinstance(d, dict) and d.get("day") == day:
                return d.get("title") or "（无）"
        return "（无）"

    @staticmethod
    def _neighbor_topics(db: Session, day: int) -> tuple[str, str]:
        """从 25 天路线表取前后日的主题。"""
        route = {r.get("day"): r for r in AiLearningRepository(db).get_day_route()}
        prev_topic = (route.get(day - 1) or {}).get("topic") or ""
        next_topic = (route.get(day + 1) or {}).get("topic") or ""
        return prev_topic, next_topic

    @staticmethod
    def _as_bullet_lines(items: list | None) -> str:
        """把字符串数组渲染成 prompt 里的项目符号列表。"""
        values = [str(i).strip() for i in (items or []) if str(i or "").strip()]
        return "\n".join(f"- {v}" for v in values) if values else "（无）"

    @staticmethod
    def _response(review: dict, reviewed_at: datetime, model: str) -> dict:
        """组装统一的审查响应体。"""
        return {
            "review": review,
            "reviewed_at": reviewed_at.isoformat(),
            "model": model,
        }


def _pretty(payload: object) -> str:
    """把待审内容渲染成 prompt 里易读的 JSON 文本。"""
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


# 全局服务单例
generation_review_service = GenerationReviewService()
