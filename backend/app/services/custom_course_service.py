"""
自定义课程服务：编排课程生命周期、按天讲义生成、小测判分与本课问答。

职责边界：
- 不直接调用 LLM 之外的 IO；所有落库经 repository。
- 生成类操作先落占位再调 LLM（大纲 / 讲义均可后台跑）；失败记 failed，不丢已有草稿。
- 小测判分把答错题写入 ``wrong_questions``（``module=自定义课程``）；
  答对题写入 ``custom_course_recall``。两处落库失败都不推翻判分返回。
- 流式问答：``prepare_ask`` 返回纯数据 dict，API 关闭 Session 后再迭代生成器。
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from app.services.generation_concurrency import pure_data, release, start_batch, claim_executor, lock_result
from app.repositories.transaction import atomic_write, commit, serialized_write
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.usage_context import QuotaExceededError, UsageAccountingError
from app.models.custom_course import (
    CustomCourse,
    CustomCourseChunk,
    CustomCourseLesson,
    CustomCourseMaterial,
)
from app.models.custom_course_recall import (
    RECALL_STATUS_DONE,
    RECALL_STATUS_PENDING,
)
from app.prompts.custom_course_lesson_prompt import LESSON_PROMPT
from app.prompts.custom_course_outline_prompt import OUTLINE_PROMPT
from app.repositories.custom_course_repository import CustomCourseRepository
from app.models.wrong_question import WrongQuestion
from app.repositories.wrong_question_repository import WrongQuestionRepository
from app.services.custom_course_chunker import chunk_lesson, chunk_material
from app.services.custom_course_constants import (
    DEFAULT_DAILY_MINUTES,
    DEFAULT_LEVEL,
    GENERATING_TIMEOUT_SECONDS,
    LESSON_FAILED,
    LESSON_GENERATING,
    LESSON_MATERIAL_BUDGET,
    LESSON_NOT_GENERATED,
    LESSON_READY,
    PASS_SCORE,
    QUIZ_TOTAL,
    SEARCHABLE_SECTIONS,
    SOURCE_MATERIALS,
    STATUS_ACTIVE,
    STATUS_COMPLETED,
    STATUS_DRAFT,
    STATUS_FAILED,
    STATUS_GENERATING,
    WRONG_QUESTION_MODULE,
)
from app.services import custom_course_llm
from app.services.custom_course_errors import (
    CustomCourseError,
    conflict,
    llm_failed,
    not_found,
)
from app.services.custom_course_llm import render
from app.services.custom_course_material_map import (
    build_material_index,
    format_mapped_block,
    sort_material_blocks,
)
from app.services.custom_course_retriever import custom_course_retriever
from app.services.custom_course_validate import (
    derive_progress,
    normalize_lesson,
    normalize_outline,
    validate_create_payload,
)
from app.services.generation_revision_prompt import render_revision_instruction
from app.services.generation_review_service import review_config_projection
from app.services.usage_service import usage_service


def _iso_stamp(value: object) -> str:
    """把时间戳收成可比较的字符串。"""
    if value is None:
        return ""
    iso = getattr(value, "isoformat", None)
    if callable(iso):
        return iso()
    return str(value)


def _next_learning_review_date() -> str:
    """小测错题的下次复习日（本地明天）。"""
    from app.services.review_service import next_learning_review_date

    return next_learning_review_date()


# 答对题第一次回来的间隔。还记得之后走 7 → 15 → 30，再一次则毕业。
_RECALL_INITIAL_INTERVAL = 7


def _shift_iso(as_of: str, days: int) -> str:
    """``as_of``（YYYY-MM-DD）加 ``days`` 天。"""
    return (date.fromisoformat(as_of) + timedelta(days=days)).isoformat()


def _today_iso() -> str:
    """与错题复习、今日待办共用的本地日期。"""
    from app.repositories.ai_learning_repository import today_iso

    return today_iso()


def _next_remembered_interval(current: int) -> int | None:
    """还记得之后的新间隔。``None`` 表示走到 30 后再记一次，状态改为 done。"""
    if current == 1:
        return _RECALL_INITIAL_INTERVAL
    if current == _RECALL_INITIAL_INTERVAL:
        return 15
    if current == 15:
        return 30
    if current == 30:
        return None
    return _RECALL_INITIAL_INTERVAL

logger = logging.getLogger(__name__)

# 问答注入知识块的兜底预算（settings 存在时优先用平台配置）
_ASK_FALLBACK_BUDGET = 4000


class CustomCourseService:
    """自定义课程服务。"""

    # ==================== 内部工具 ====================

    def _require_course(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """取属主课程；不存在 / 非属主一律 ``not_found``（404）。"""
        course = CustomCourseRepository(db).get_course(user_id, course_id)
        if course is None:
            raise not_found()
        return course

    def _join_blocks(self, blocks: list[str], budget: int) -> str:
        """按顺序拼接文本块至预算上限，超出则截断并标注。"""
        parts: list[str] = []
        used = 0
        for block in blocks:
            if used + len(block) > budget:
                remaining = budget - used
                if remaining < 200:
                    break
                parts.append(block[:remaining] + "\n…（资料过长已截断）")
                used = budget
                break
            parts.append(block)
            used += len(block)
        return "\n\n".join(parts)

    def _material_index(
        self,
        db: Session,
        user_id: str,
        course_id: int,
        materials: list[CustomCourseMaterial],
    ) -> tuple[str, set[str]]:
        """
        构建大纲 prompt 的「资料块索引 + 开头节选」（资料地图规格 §3.1）。

        ★ 索引取自**已落库的 material chunk**（与 BM25 语料、讲义按图索骥同一批行），
        不重新 ``chunk_material``，避免 chunker 行为漂移导致地图与实际语料不一致。
        返回 ``(注入文本, 合法 ref 集合)``；无资料时文本为空。
        """
        chunks = CustomCourseRepository(db).list_chunks(
            user_id, course_id, section_types=("material",)
        )
        blocks = sort_material_blocks(
            [
                {"anchor": c.anchor, "title": c.title, "seq": c.seq, "content": c.content}
                for c in chunks
            ]
        )
        head = materials[0].content if materials else ""
        return build_material_index(blocks, head_excerpt=head)

    @staticmethod
    def _text_or_empty(value: str | None) -> str:
        """
        把选填自由文本收敛成去空白的字符串，``None`` → ``""``。

        ★ 必须在**写入前**收敛：``create_all()`` 建出的列是 ``TEXT NOT NULL`` 且无
        server default（Python 侧 ``default=""`` 不生成 SQL default），直接写 ``None``
        会 ``IntegrityError``；而 ``sync_schema`` 补出的列虽是 nullable，收敛后两侧行为一致。
        prompt 侧也依赖它——``render`` 只做 ``str()``，``None`` 会被原样写成 "None"。
        """
        return (value or "").strip()

    def _generate_outline(
        self,
        *,
        topic: str,
        level: str | None,
        target_days: int | None,
        daily_minutes: int | None,
        description: str,
        learner_identity: str,
        source_mode: str,
        material_excerpts: str,
        valid_refs: set[str] | None = None,
        user_prompt: str | None = None,
    ) -> tuple[dict, dict]:
        """
        调用 LLM 生成并归一化大纲，返回 ``(原始 JSON, 归一化大纲)``。

        Args:
            material_excerpts: 已渲染好的「块索引 + 开头节选」；空串 → 「（无资料）」。
            valid_refs: 合法资料块 anchor 集合，用于过滤 ``days[].material_refs``。
            user_prompt: 自定义 user prompt（缺省用 topic；修订时传修订指令）。
        """
        excerpts = material_excerpts or "（无资料）"
        system = render(
            OUTLINE_PROMPT,
            {
                "topic": topic,
                "level": level or DEFAULT_LEVEL,
                "target_days": target_days if target_days is not None else "（未指定，由你决定）",
                "daily_minutes": daily_minutes or DEFAULT_DAILY_MINUTES,
                "description": description or "（未提供）",
                "learner_identity": learner_identity or "（未提供）",
                "source_mode": source_mode,
                "material_excerpts": excerpts,
            },
        )
        raw = self._complete_outline_json(system, user_prompt or topic)
        outline = normalize_outline(raw, target_days, valid_refs)
        return raw, outline

    @staticmethod
    def _complete_outline_json(system: str, topic: str) -> dict:
        """
        调 LLM 取大纲 JSON，并把 LLM 侧异常统一映射为 ``llm_failed``（502）。

        ★ 必须包这一层：``openai`` 的鉴权/网络/限流异常都不是 ``CustomCourseError``，
        不转换就会穿过 API 层的 ``except CustomCourseError`` 逃逸成**裸 500**
        （症状：前端只看到 ``Internal Server Error``，无法判断是 Key 失效还是模型出错）。
        口径与 ``get_or_create_lesson`` 的讲义生成保持一致。
        """
        try:
            usage_service.assert_current_quota()
            return custom_course_llm.complete_json(system, topic, temperature=0.3)
        except (QuotaExceededError, UsageAccountingError):
            raise
        except Exception as e:  # noqa: BLE001
            if isinstance(e, CustomCourseError):
                raise
            logger.warning("自定义课程大纲生成失败: %s", type(e).__name__)
            raise llm_failed("模型调用失败，请稍后重试") from None

    def _ensure_progress_row(
        self,
        db: Session,
        user_id: str,
        course_id: int,
        day: int,
        studied: bool = False,
    ):
        """确保某天进度行存在；``studied`` 时首次写入 ``studied_at``。"""
        repo = CustomCourseRepository(db)
        row = repo.get_progress_day(user_id, course_id, day)
        if row is None:
            return repo.upsert_progress(
                {
                    "user_id": user_id,
                    "course_id": course_id,
                    "day": day,
                    "quiz_score": None,
                    "quiz_total": QUIZ_TOTAL,
                    "quiz_taken": False,
                    "passed": False,
                    "answers": [],
                    "studied_at": datetime.utcnow() if studied else None,
                }
            )
        if studied and row.studied_at is None:
            return repo.upsert_progress(
                {
                    "user_id": user_id,
                    "course_id": course_id,
                    "day": day,
                    "studied_at": datetime.utcnow(),
                }
            )
        return row

    def _lesson_view(self, course: CustomCourse, row: CustomCourseLesson) -> dict:
        """
        讲义视图：剥离 quiz 的 answer / explanation。

        ★ **不返回** ``ai_review``（CHG-026）：本接口的契约是「学习视图、quiz 无答案」，
        而被审查结论引用的问题描述可能直接点出答案。审查结论只走独立的
        ``GET /lessons/{day}/ai-review``（质检面板专用）。
        这里只带**配置投影**，让前端知道「本部署能不能审」。
        """
        day_title = ""
        for item in (course.outline or {}).get("days") or []:
            if item.get("day") == row.day:
                day_title = item.get("title", "")
                break
        return {
            "course_id": course.id,
            "day": row.day,
            "day_title": day_title,
            "status": row.status,
            "lesson_markdown": row.lesson_markdown,
            "knowledge_points": list(row.knowledge_points or []),
            "quiz": [
                {"index": i, "question": q.get("question", ""), "options": q.get("options", [])}
                for i, q in enumerate(row.quiz or [], start=1)
            ],
            "error_message": row.error_message or "",
            **review_config_projection(),
        }

    def _lesson_response(
        self, db: Session, user_id: str, course: CustomCourse, row: CustomCourseLesson
    ) -> dict:
        """学习视图加上上一天错题条。查询本身不写库。"""
        view = self._lesson_view(course, row)
        view["prior_misses"] = self._prior_misses(db, user_id, course.id, row.day)
        return view

    def _prior_misses(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> list[dict]:
        """只读列出上一天仍未掌握的错题题干。自建课知识点字段无展示意义，返回空串。"""
        if day <= 1:
            return []
        prior_day = day - 1
        rows = (
            db.query(WrongQuestion)
            .filter(
                WrongQuestion.user_id == user_id,
                WrongQuestion.module == WRONG_QUESTION_MODULE,
                WrongQuestion.mastery_level < 2,
            )
            .order_by(WrongQuestion.id.desc())
            .all()
        )
        seen: set[str] = set()
        out: list[dict] = []
        for row in rows:
            training = row.similar_training if isinstance(row.similar_training, dict) else {}
            try:
                if int(training.get("day")) != prior_day:
                    continue
                if int(training.get("course_id")) != course_id:
                    continue
            except (TypeError, ValueError):
                continue
            question = (row.question or "").strip()
            if not question or question in seen:
                continue
            seen.add(question)
            out.append({"question": question[:80], "knowledge_point": ""})
            if len(out) >= 3:
                break
        return out

    @staticmethod
    def _clear_lesson_ai_review(row: CustomCourseLesson) -> None:
        """清空讲义 AI 审查三列（CHG-026）。

        内容一被重写，旧结论必须失效——「上一版的审查意见配新讲义」
        比没有审查更误导。调用点见 ``get_or_create_lesson``
        （进入 ``generating`` 时，以及写成 ``ready`` 时各清一次，后者是防御）。
        """
        row.ai_review = {}
        row.ai_reviewed_at = None
        row.ai_review_model = ""

    # ==================== 课程生命周期 ====================

    def create_course(
        self, db: Session, user_id: str, payload, *, run_llm: bool = True
    ) -> CustomCourse:
        """
        创建课程占位行（status=generating）。

        默认 ``run_llm=True``（单测 / 同步路径）：占位后立刻填大纲 → draft。
        API 走 ``run_llm=False``，由后台任务调用 ``fill_outline``。
        """
        validate_create_payload(payload)

        materials = list(getattr(payload, "materials", None) or [])
        source_mode = SOURCE_MATERIALS if materials else "llm"

        # 选填自由文本：先收敛（None → ""），再同时供 prompt 与落库使用（见 _text_or_empty）
        description = self._text_or_empty(getattr(payload, "description", None))
        learner_identity = self._text_or_empty(getattr(payload, "learner_identity", None))
        topic = getattr(payload, "topic", "").strip()

        repo = CustomCourseRepository(db)
        row = CustomCourse(
            user_id=user_id,
            topic=topic,
            title=topic[:200] or "未命名课程",
            level=getattr(payload, "level", None) or DEFAULT_LEVEL,
            target_days=getattr(payload, "target_days", None),
            daily_minutes=getattr(payload, "daily_minutes", None),
            description=description,
            learner_identity=learner_identity,
            source_mode=source_mode,
            status=STATUS_GENERATING,
            generation_version=1,
            outline={},
            assumptions=[],
            follow_up_question="",
            raw_outline_llm="",
            error_message="",
            generating_started_at=datetime.utcnow(),
            confirmed_at=None,
        )
        try:
            repo.create_course(row)

            if materials:
                material_rows = repo.add_materials(
                    [
                        CustomCourseMaterial(
                            course_id=row.id,
                            user_id=user_id,
                            name=getattr(m, "name", "") or "",
                            content=getattr(m, "text", "") or "",
                            char_count=len(getattr(m, "text", "") or ""),
                        )
                        for m in materials
                    ]
                )
                chunk_rows: list[CustomCourseChunk] = []
                for m in material_rows:
                    for b in chunk_material(m.name, m.content):
                        chunk_rows.append(
                            CustomCourseChunk(
                                course_id=row.id,
                                user_id=user_id,
                                origin=b["origin"],
                                day=b["day"],
                                section_type=b["section_type"],
                                seq=b["seq"],
                                title=b["title"],
                                content=b["content"],
                                anchor=f"material:{m.id}:{b['seq']}",
                                char_count=len(b["content"]),
                            )
                        )
                repo.upsert_chunks(user_id, row.id, chunk_rows)
                custom_course_retriever.invalidate(user_id, row.id)
        except Exception:
            db.rollback()
            raise
        if run_llm:
            row = self.fill_outline(db, user_id, row.id, version=row.generation_version)
        return row

    def begin_regenerate_outline(self, db: Session, user_id: str, course_id: int):
        """把草稿/失败课标记为 generating，供后台 ``fill_outline``。不调 LLM。"""
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_GENERATING and not self._is_course_stale(course):
            raise conflict("正在生成大纲", code="generating")
        if course.status not in (STATUS_DRAFT, STATUS_FAILED, STATUS_GENERATING):
            raise conflict("课程已确认，不能重新生成大纲")
        version = start_batch(db, course, {"status": STATUS_GENERATING, "error_message": "",
            "generating_started_at": datetime.utcnow()})
        if version is None:
            raise conflict("大纲已变化，请重试")
        accepted = pure_data(course)
        accepted.generation_version = version
        commit(db)
        return accepted

    def fill_outline(self, db: Session, user_id: str, course_id: int, *,
                     user_prompt: str | None = None, version: int | None = None) -> CustomCourse:
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_DRAFT and (course.outline or {}).get("days"):
            return course
        if course.status != STATUS_GENERATING:
            raise conflict("当前状态不能生成大纲")
        version = course.generation_version if version is None else version
        token = claim_executor(db, course, version)
        if token is None:
            raise conflict("正在生成大纲", code="generating")
        materials = CustomCourseRepository(db).list_materials(user_id, course_id)
        material_excerpts, valid_refs = self._material_index(db, user_id, course_id, materials)
        data = pure_data(course)
        had_outline = bool((data.outline or {}).get("days"))
        release(db)
        try:
            raw, outline = self._generate_outline(topic=data.topic, level=data.level,
                target_days=data.target_days, daily_minutes=data.daily_minutes,
                description=data.description or "", learner_identity=data.learner_identity or "",
                source_mode=data.source_mode, material_excerpts=material_excerpts,
                valid_refs=valid_refs, user_prompt=user_prompt)
        except Exception as exc:
            fresh = lock_result(db, CustomCourse, course_id, user_id, version, token)
            if fresh is not None:
                fresh.status = STATUS_DRAFT if had_outline else STATUS_FAILED
                fresh.error_message = "额度不足" if isinstance(exc, QuotaExceededError) else "生成失败，请重试"
                fresh.generating_started_at = None
                fresh.execution_token = None
                commit(db)
            else:
                db.rollback()
            if isinstance(exc, (QuotaExceededError, UsageAccountingError, CustomCourseError)):
                raise
            raise llm_failed("生成失败，请重试") from None
        fresh = lock_result(db, CustomCourse, course_id, user_id, version, token)
        if fresh is None:
            db.rollback()
            raise conflict("大纲已变化，请刷新")
        fresh.title = outline["title"]
        fresh.outline = outline
        fresh.assumptions = outline.get("assumptions") or []
        fresh.follow_up_question = outline.get("follow_up_question") or ""
        fresh.raw_outline_llm = json.dumps(raw, ensure_ascii=False)
        fresh.status = STATUS_DRAFT
        fresh.error_message = ""
        fresh.generating_started_at = None
        fresh.execution_token = None
        fresh.outline_ai_review = {}
        fresh.outline_ai_reviewed_at = None
        fresh.outline_ai_review_model = ""
        commit(db)
        db.refresh(fresh)
        return fresh

    def mark_outline_failed(self, db: Session, user_id: str, course_id: int, message: str,
                            version: int | None = None) -> None:
        course = self._require_course(db, user_id, course_id)
        if course.status != STATUS_GENERATING or (version is not None and course.generation_version != version):
            return
        version = course.generation_version if version is None else version
        token = claim_executor(db, course, version)
        if token is None:
            return
        course = lock_result(db, CustomCourse, course_id, user_id, version, token)
        if course is not None:
            course.status = STATUS_DRAFT if (course.outline or {}).get("days") else STATUS_FAILED
            course.error_message = message
            course.generating_started_at = None
            course.execution_token = None
            commit(db)

    @staticmethod
    def _is_course_stale(course: CustomCourse) -> bool:
        """课程大纲 ``generating`` 是否已超时（崩溃残留）。"""
        started = course.generating_started_at
        if started is None:
            return True
        return (datetime.utcnow() - started).total_seconds() > GENERATING_TIMEOUT_SECONDS

    def regenerate_outline(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """重新生成大纲（仅 draft / failed）。失败保留旧大纲。同步路径供单测。"""
        accepted = self.begin_regenerate_outline(db, user_id, course_id)
        return self.fill_outline(db, user_id, course_id, version=accepted.generation_version)

    def revise_outline(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """
        按审查意见修订草稿大纲（仅 draft，且必须已审查出问题）。

        与 ``regenerate_outline``（从零重写）的区别：把当前大纲原文与审查
        ``issues`` 一起回喂主模型，让它**只改被指出的点**。

        Raises:
            CustomCourseError: 404 非本人；409 非 draft；400 未审查或无 issues。
        """
        course = self._require_course(db, user_id, course_id)
        if course.status != STATUS_DRAFT:
            raise conflict("课程已确认，不能修订大纲")

        # 审查结论为空或未指出任何问题 → 无从修订（400）
        review = course.outline_ai_review or {}
        if not review.get("issues"):
            raise CustomCourseError("请先审查大纲，再按审查意见修订", status_code=400)

        instruction = render_revision_instruction(course.outline or {}, review)
        claimed = self.begin_regenerate_outline(db, user_id, course_id)
        return self.fill_outline(db, user_id, course_id, user_prompt=instruction,
                                 version=claimed.generation_version)

    @serialized_write
    def confirm(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """确认开课（draft → active）。Day 1 预生成由 API 层挂 BackgroundTasks。"""
        course = CustomCourseRepository(db).lock_course(user_id, course_id)
        if course is None:
            raise not_found("课程不存在")
        if course.status == STATUS_GENERATING:
            raise conflict("大纲仍在生成，请稍候", code="generating")
        if course.status == STATUS_FAILED:
            raise conflict("大纲生成失败，请重新生成后再确认", code="failed")
        if course.status in (STATUS_ACTIVE, STATUS_COMPLETED):
            return course
        if course.status != STATUS_DRAFT:
            raise conflict("课程已确认")
        if course.execution_token is not None:
            raise conflict("大纲仍在生成，请稍候", code="generating")
        # 防脏数据：再跑一遍大纲校验
        normalize_outline(course.outline or {}, course.target_days)

        course.status = STATUS_ACTIVE
        course.confirmed_at = datetime.utcnow()
        CustomCourseRepository(db).save_course(course)
        return course

    def get_detail(self, db: Session, user_id: str, course_id: int) -> dict:
        """课程详情（含大纲与推导进度）。"""
        course = self._require_course(db, user_id, course_id)
        repo = CustomCourseRepository(db)
        rows = repo.list_progress(user_id, course_id)
        derived = derive_progress(course.outline or {}, rows, course.status)
        return {
            "id": course.id,
            "title": course.title,
            "topic": course.topic,
            "level": course.level,
            "source_mode": course.source_mode,
            "status": course.status,
            "target_days": course.target_days,
            "daily_minutes": course.daily_minutes,
            # or "" 兜底：sync_schema 补出的列可空，老行理论上可能为 NULL
            "description": course.description or "",
            "learner_identity": course.learner_identity or "",
            "outline": course.outline or {},
            "assumptions": list(course.assumptions or []),
            "follow_up_question": course.follow_up_question or "",
            "materials_count": len(repo.list_materials(user_id, course_id)),
            "created_at": course.created_at.isoformat() if course.created_at else "",
            "confirmed_at": course.confirmed_at.isoformat() if course.confirmed_at else "",
            # AI 审查结论（CHG-026）。大纲不含小测答案，可跟详情一起返回。
            # or {} / or "" 兜底：sync_schema 补出的列可空，老行可能为 NULL。
            "outline_ai_review": course.outline_ai_review or {},
            "outline_ai_reviewed_at": (
                course.outline_ai_reviewed_at.isoformat()
                if course.outline_ai_reviewed_at
                else ""
            ),
            "outline_ai_review_model": course.outline_ai_review_model or "",
            "error_message": course.error_message or "",
            **review_config_projection(),
            **derived,
        }

    def course_touched_at_map(self, db: Session, user_id: str) -> dict[int, str]:
        """每门课最近活动时间：进度行 updated_at 的最大值，否则课程 updated_at。只读。"""
        repo = CustomCourseRepository(db)
        result: dict[int, str] = {}
        for course in repo.list_courses(user_id):
            touched = _iso_stamp(course.updated_at)
            for row in repo.list_progress(user_id, course.id):
                key = _iso_stamp(row.updated_at)
                if key > touched:
                    touched = key
            result[course.id] = touched
        return result

    def list_courses(self, db: Session, user_id: str) -> list[dict]:
        """课程列表（含推导进度）。"""
        repo = CustomCourseRepository(db)
        items: list[dict] = []
        for course in repo.list_courses(user_id):
            rows = repo.list_progress(user_id, course.id)
            derived = derive_progress(course.outline or {}, rows, course.status)
            items.append(
                {
                    "id": course.id,
                    "title": course.title,
                    "topic": course.topic,
                    "status": course.status,
                    "total_days": derived["total_days"],
                    "passed_days": derived["passed_days"],
                    "max_unlocked_day": derived["max_unlocked_day"],
                    "current_day": derived["current_day"],
                    "created_at": course.created_at.isoformat() if course.created_at else "",
                }
            )
        return items

    def delete_course(self, db: Session, user_id: str, course_id: int) -> None:
        """级联删除本课全部行并失效检索桶。"""
        if not CustomCourseRepository(db).delete_course(user_id, course_id):
            raise not_found()
        custom_course_retriever.invalidate(user_id, course_id)

    # ==================== 按天讲义 ====================

    def _render_lesson_prompt(self, db: Session, course: CustomCourse, day: int) -> str:
        """
        构造讲义生成的系统 prompt（当日大纲定位 + 检索资料节选）。

        供 ``get_or_create_lesson``（正常生成）与 ``revise_lesson``（按意见修订）共用，
        两者只是 user_prompt 不同。
        """
        lessons = (course.outline or {}).get("days") or []
        item = next((d for d in lessons if d.get("day") == day), {})
        day_title = item.get("title", "")
        objectives = item.get("objectives") or []
        prev_title = next(
            (d.get("title", "") for d in lessons if d.get("day") == day - 1), ""
        )
        next_title = next(
            (d.get("title", "") for d in lessons if d.get("day") == day + 1), ""
        )

        query = f"{day_title} {' '.join(str(o) for o in objectives)}".strip()

        # ① 按大纲回填的 material_refs 精确取块（主体），按 refs 顺序重排
        refs = item.get("material_refs") or []
        mapped: list[CustomCourseChunk] = []
        if refs:
            found = CustomCourseRepository(db).get_chunks_by_anchors(
                course.user_id, course.id, [str(r) for r in refs]
            )
            by_anchor = {c.anchor: c for c in found}
            mapped = [by_anchor[a] for a in (str(r) for r in refs) if a in by_anchor]

        mapped_text = self._join_blocks(
            [format_mapped_block(c.anchor, c.title, c.content) for c in mapped],
            LESSON_MATERIAL_BUDGET,
        )
        remaining = LESSON_MATERIAL_BUDGET - len(mapped_text)

        # ② BM25 补充：填满剩余预算，排除已取块（老课无 refs 时即现状行为）
        extra_text = ""
        if remaining > 200:
            hits = custom_course_retriever.search(
                db, query, course.user_id, course.id, top_k=5, sections=("material",)
            )
            mapped_anchors = {c.anchor for c in mapped}
            extra = [h["content"] for h in hits if h["anchor"] not in mapped_anchors]
            extra_text = self._join_blocks(extra, remaining)

        sections: list[str] = []
        if mapped_text:
            sections.append("【本天指定参考资料】\n" + mapped_text)
        if extra_text:
            sections.append("【补充检索资料】\n" + extra_text)
        excerpts = "\n\n".join(sections) or "（无资料）"

        return render(
            LESSON_PROMPT,
            {
                "day": day,
                "day_title": day_title,
                "objectives": "；".join(str(o) for o in objectives) or "（无）",
                "prev_title": prev_title or "（无）",
                "next_title": next_title or "（无）",
                # 课程级背景：只影响讲解方式，不放松「只讲今天」的门控（见 prompt 硬约束 4）
                "course_topic": course.topic or "（无）",
                "course_description": course.description or "（未提供）",
                "learner_identity": course.learner_identity or "（未提供）",
                "source_mode": course.source_mode,
                "material_excerpts": excerpts,
            },
        )

    def _require_unlocked_lesson_context(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> tuple[CustomCourse, CustomCourseRepository]:
        """门控：须已确认、天已解锁。返回 (course, repo)。"""
        course = self._require_course(db, user_id, course_id)
        if course.status in (STATUS_DRAFT, STATUS_GENERATING, STATUS_FAILED):
            raise conflict("请先确认大纲")

        total = int((course.outline or {}).get("total_days") or 0)
        if not (1 <= day <= total):
            raise not_found()

        repo = CustomCourseRepository(db)
        derived = derive_progress(
            course.outline or {}, repo.list_progress(user_id, course_id), course.status
        )
        if day > derived["current_day"]:
            raise not_found()
        return course, repo

    def get_lesson(self, db: Session, user_id: str, course_id: int, day: int) -> dict:
        """只读取某天讲义，**绝不**调用 LLM。

        无行 → 404 ``not_generated``；generating 未超时 → 409 ``generating``。
        """
        course, repo = self._require_unlocked_lesson_context(db, user_id, course_id, day)
        row = repo.get_lesson(user_id, course_id, day)
        if row is None:
            raise CustomCourseError("讲义尚未生成", status_code=404, code="not_generated")
        if row.status == LESSON_READY:
            self._ensure_progress_row(db, user_id, course_id, day, studied=True)
            return self._lesson_response(db, user_id, course, row)
        if row.status == LESSON_GENERATING and not self._is_stale(row):
            raise conflict("正在生成当天讲义", code="generating")
        return self._lesson_response(db, user_id, course, row)

    def get_lesson_status(self, db: Session, user_id: str, course_id: int, day: int) -> str:
        """
        **只读**取某天讲义的状态（首页聚合专用）。

        与 ``get_lesson`` 的关键区别：``get_lesson`` 在讲义 ready 时会调
        ``_ensure_progress_row(..., studied=True)`` 写 ``studied_at``，并且会因门控
        抛 404 / 409。聚合场景只需要「状态」这一个事实，因此这里只 SELECT，
        **不写库、不抛异常、不调 LLM**。

        Args:
            db: 数据库会话。
            user_id: 当前用户。
            course_id: 课程 ID。
            day: 目标天数。

        Returns:
            ``ready`` / ``generating`` / ``failed``；查无讲义行（尚未生成）时返回
            ``LESSON_NOT_GENERATED``。
        """
        row = CustomCourseRepository(db).get_lesson(user_id, course_id, day)
        if row is None:
            return LESSON_NOT_GENERATED
        return row.status

    def get_day_brief(self, db: Session, user_id: str, course_id: int, day: int) -> dict:
        """
        只读取某天的「今日这一讲」摘要事实（首页聚合专用）。

        ★ 严格只读：只 SELECT，不写库、不调 LLM、不抛门控异常。
        与 ``get_lesson`` 的关键区别：后者在讲义 ready 时会写 ``studied_at``。

        Args:
            db: 数据库会话。
            user_id: 当前登录用户（必填，无默认值）。
            course_id: 课程 ID。
            day: 目标天数。

        Returns:
            ``{"title": str, "summary": str, "quiz_total": int}``；课程不存在时全空。
        """
        repo = CustomCourseRepository(db)
        course = repo.get_course(user_id, course_id)
        if course is None:
            return {"title": "", "summary": "", "quiz_total": 0}
        item = next(
            (d for d in (course.outline or {}).get("days") or [] if d.get("day") == day),
            {},
        )
        objectives = [
            str(o).strip() for o in (item.get("objectives") or []) if str(o or "").strip()
        ]
        row = repo.get_lesson(user_id, course_id, day)
        quiz_total = (
            len(row.quiz or []) if row is not None and row.status == LESSON_READY else 0
        )
        return {
            "title": str(item.get("title") or "").strip(),
            "summary": objectives[0] if objectives else "",
            "quiz_total": quiz_total,
        }

    def start_lesson_generation(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> dict:
        """占位 generating，不调 LLM。已 ready 则直接返回。"""
        course, repo = self._require_unlocked_lesson_context(db, user_id, course_id, day)
        row = self._claim_lesson_row(db, repo, course, course_id, user_id, day)
        view = self._lesson_response(db, user_id, course, row)
        view["generation_version"] = getattr(row, "_claimed_generation_version", row.generation_version)
        return view

    def complete_claimed_lesson(
        self, db: Session, user_id: str, course_id: int, day: int, version: int | None = None
    ) -> dict | None:
        """后台：对已占位的 generating 行跑 LLM。行不存在 / 已 ready 则早退。"""
        course, repo = self._require_unlocked_lesson_context(db, user_id, course_id, day)
        row = repo.get_lesson(user_id, course_id, day)
        if row is None or row.status == LESSON_READY:
            return None
        if row.status != LESSON_GENERATING:
            return None
        return self._complete_lesson_generation(db, course, row, version=version)

    def get_or_create_lesson(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> dict:
        """
        读或同步生成某天讲义。返回的 quiz **不含答案**。

        锁定期（``day > current_day``）与越界天一律 404。
        供单测与后台预生成；HTTP GET 改走 ``get_lesson``。
        """
        course, repo = self._require_unlocked_lesson_context(db, user_id, course_id, day)
        row = self._claim_lesson_row(db, repo, course, course_id, user_id, day)
        if row.status == LESSON_READY:
            return self._lesson_response(db, user_id, course, row)
        return self._complete_lesson_generation(db, course, row,
            version=getattr(row, "_claimed_generation_version", row.generation_version))

    def _claim_lesson_row(
        self,
        db: Session,
        repo: CustomCourseRepository,
        course: CustomCourse,
        course_id: int,
        user_id: str,
        day: int,
    ) -> CustomCourseLesson:
        """取得 ready 行，或占位 generating。他人正在生成则 409。"""
        row = repo.get_lesson(user_id, course_id, day)
        if row is not None and row.status == LESSON_READY:
            self._ensure_progress_row(db, user_id, course_id, day, studied=True)
            return row
        usage_service.assert_current_quota()
        if row is not None and row.status == LESSON_GENERATING and not self._is_stale(row):
            raise conflict("正在生成当天讲义", code="generating")
        if row is None:
            try:
                row = repo.add_lesson(CustomCourseLesson(course_id=course_id, user_id=user_id,
                    day=day, status=LESSON_GENERATING, generation_version=1,
                    generating_started_at=datetime.utcnow()))
                row._claimed_generation_version = 1
                return row
            except IntegrityError:
                db.rollback()
                raise conflict("正在生成当天讲义", code="generating") from None
        version = start_batch(db, row, {"status": LESSON_GENERATING,
            "generating_started_at": datetime.utcnow(), "error_message": "",
            "lesson_markdown": "", "knowledge_points": [], "quiz": [], "quiz_spares": [],
            "raw_llm_output": "", "ai_review": {}, "ai_reviewed_at": None, "ai_review_model": ""})
        if version is None:
            raise conflict("正在生成当天讲义", code="generating")
        commit(db)
        db.refresh(row)
        row._claimed_generation_version = version
        return row

    def _complete_lesson_generation(self, db: Session, course: CustomCourse,
                                    row: CustomCourseLesson, *, version: int | None = None) -> dict:
        version = row.generation_version if version is None else version
        row_id, user_id, course_id, day = row.id, row.user_id, row.course_id, row.day
        token = claim_executor(db, row, version)
        if token is None:
            raise conflict("正在生成当天讲义", code="generating")
        system = self._render_lesson_prompt(db, course, day)
        release(db)
        try:
            raw = custom_course_llm.complete_json(system, f"请生成第 {day} 天的讲义", temperature=0.3)
            normalized = normalize_lesson(raw)
        except Exception as exc:
            fresh = lock_result(db, CustomCourseLesson, row_id, user_id, version, token)
            if fresh is not None:
                fresh.status = LESSON_FAILED
                fresh.error_message = "额度不足" if isinstance(exc, QuotaExceededError) else "生成失败，请重试"
                fresh.execution_token = None
                commit(db)
            else:
                db.rollback()
            if isinstance(exc, (QuotaExceededError, UsageAccountingError, CustomCourseError)):
                raise
            raise llm_failed("生成失败，请重试") from None
        with atomic_write(db, user_id):
            fresh = lock_result(db, CustomCourseLesson, row_id, user_id, version, token)
            if fresh is None:
                raise conflict("讲义已变化，请刷新")
            self._store_lesson(fresh, normalized, raw)
            repo = CustomCourseRepository(db)
            self._rebuild_lesson_chunks(repo, user_id, course_id, day, fresh.lesson_markdown, fresh.quiz)
            self._ensure_progress_row(db, user_id, course_id, day, studied=True)
        course = self._require_course(db, user_id, course_id)
        return self._lesson_response(db, user_id, course, fresh)

    def _store_lesson(self, row, normalized, raw):
        row.status = LESSON_READY
        row.lesson_markdown = normalized["lesson_markdown"]
        row.knowledge_points = normalized["knowledge_points"]
        row.quiz = normalized["quiz"]
        row.quiz_spares = normalized["quiz_spares"]
        row.raw_llm_output = json.dumps(raw, ensure_ascii=False)
        row.error_message = ""
        row.generating_started_at = None
        row.execution_token = None
        self._clear_lesson_ai_review(row)

    @staticmethod
    def _is_stale(row: CustomCourseLesson) -> bool:
        """``generating`` 是否已超时（崩溃残留）。"""
        started = row.generating_started_at
        if started is None:
            return True
        return (datetime.utcnow() - started).total_seconds() > GENERATING_TIMEOUT_SECONDS

    def revise_lesson(self, db: Session, user_id: str, course_id: int, day: int) -> dict:
        """
        按审查意见修订某天已就绪的讲义（同步重写，含小测）。

        与 ``get_or_create_lesson`` 的区别：``ready`` 不直接返回，而是把当前
        讲义原文与审查 ``issues`` 回喂主模型强制重写。

        修订成功后：
        - 清空 ``ai_review`` 三列（内容重写 → 旧结论失效）；
        - **重置该天小测进度**（quiz_taken/passed/score/answers 清空、studied_at 保留）：
          题目已变，旧成绩对新题无意义；
        - 重建讲义 chunk 并失效检索桶。

        修订失败（LLM / 校验）**不落库**，旧稿原样保留。

        Raises:
            CustomCourseError: 404 非本人/越界/无讲义行；409 非 ready；400 未审查；502 LLM 失败。
        """
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_DRAFT:
            raise conflict("请先确认大纲")

        total = int((course.outline or {}).get("total_days") or 0)
        if not (1 <= day <= total):
            raise not_found()

        repo = CustomCourseRepository(db)
        derived = derive_progress(course.outline or {}, repo.list_progress(user_id, course_id), course.status)
        if day > derived["current_day"]:
            raise not_found()

        row = repo.get_lesson(user_id, course_id, day)
        if row is None:
            raise not_found()
        if row.status != LESSON_READY:
            raise conflict(f"讲义当前状态为 {row.status}，只有已就绪的讲义可以修订", code="not_ready")

        # 审查结论为空或未指出任何问题 → 无从修订（400），与 revise_outline 口径一致
        review = row.ai_review or {}
        if not review.get("issues"):
            raise CustomCourseError("请先审查讲义，再按审查意见修订", status_code=400)

        # 修订指令 payload：与审查指纹覆盖范围一致（讲义 + 知识点 + 小测含答案）
        payload = {
            "lesson_markdown": row.lesson_markdown or "",
            "knowledge_points": list(row.knowledge_points or []),
            "quiz": list(row.quiz or []),
            "quiz_spares": list(row.quiz_spares or []),
        }
        system = self._render_lesson_prompt(db, course, day)
        user_prompt = render_revision_instruction(payload, review)

        usage_service.assert_current_quota()
        version = start_batch(db, row, {"status": LESSON_READY})
        if version is None:
            raise conflict("讲义已变化，请刷新")
        commit(db)
        token = claim_executor(db, row, version, status=LESSON_READY)
        if token is None:
            raise conflict("正在生成当天讲义", code="generating")
        row_id = row.id
        release(db)
        try:
            raw = custom_course_llm.complete_json(system, user_prompt, temperature=0.3)
            normalized = normalize_lesson(raw)
        except (QuotaExceededError, UsageAccountingError):
            self._release_ready_claim(db, row_id, user_id, version, token)
            raise
        except Exception as e:  # noqa: BLE001
            self._release_ready_claim(db, row_id, user_id, version, token)
            # 失败不落库：旧稿保留，用户可重试
            if isinstance(e, CustomCourseError):
                raise
            logger.warning("讲义按审查意见修订失败: %s", type(e).__name__)
            raise llm_failed("模型调用失败，请稍后重试") from None

        with atomic_write(db, user_id):
            row = lock_result(db, CustomCourseLesson, row_id, user_id, version, token, status=LESSON_READY)
            if row is None:
                raise conflict("讲义已变化，请刷新")
            row.execution_token = None
            course = self._require_course(db, user_id, course_id)
            row.lesson_markdown = normalized["lesson_markdown"]
            row.knowledge_points = normalized["knowledge_points"]
            row.quiz = normalized["quiz"]
            row.quiz_spares = normalized["quiz_spares"]
            row.raw_llm_output = json.dumps(raw, ensure_ascii=False)
            row.error_message = ""
            # 内容被重写 → 旧审查结论立即失效（CHG-026），清完前端质检面板清单会消失
            self._clear_lesson_ai_review(row)
            repo.save_lesson(row)
            # 题目已变：旧快照与新题的 question_index 会撞唯一键，且内容已脱节。
            repo.delete_day_recalls(user_id, course_id, day)

            # 重置该天小测进度：题目已变，旧成绩对新题无意义。
            # upsert_progress 为部分字段更新（只 setattr 传入的 key），studied_at 自动保留。
            self._reset_day_quiz(repo, user_id, course_id, day)

            # 切块入库并失效检索桶（与 get_or_create_lesson 生成成功后的写回段一致）
            self._rebuild_lesson_chunks(
                repo, user_id, course_id, day, row.lesson_markdown, row.quiz
            )

        return self._lesson_response(db, user_id, course, row)

    def regenerate_lesson(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> dict:
        """
        整单重生成某天已就绪讲义（不依赖审查意见）。

        与 ``revise_lesson`` 同为同步重写、失败不落库。区别：
        - 不要求已审查；用首次生成的 user prompt，不回喂 issues；
        - **只允许当前学习天**（``day == current_day``），避免把已通过的天
          改掉后打乱 2/3 门控链。已通过的当前天（课程最后一天）会重置该天
          成绩，并把 ``completed`` 收回 ``active``。

        Raises:
            CustomCourseError: 404 非本人/越界/无讲义；409 非当前天或非 ready；502 LLM。
        """
        course, repo = self._require_unlocked_lesson_context(db, user_id, course_id, day)
        derived = derive_progress(
            course.outline or {}, repo.list_progress(user_id, course_id), course.status
        )
        if day != derived["current_day"]:
            raise conflict("只能重生成当前正在学习的一天", code="not_current_day")

        row = repo.get_lesson(user_id, course_id, day)
        if row is None:
            raise not_found()
        if row.status != LESSON_READY:
            raise conflict(
                f"讲义当前状态为 {row.status}，只有已就绪的讲义可以重生成",
                code="not_ready",
            )

        system = self._render_lesson_prompt(db, course, day)
        usage_service.assert_current_quota()
        version = start_batch(db, row, {"status": LESSON_READY})
        if version is None:
            raise conflict("讲义已变化，请刷新")
        commit(db)
        token = claim_executor(db, row, version, status=LESSON_READY)
        if token is None:
            raise conflict("正在生成当天讲义", code="generating")
        row_id = row.id
        release(db)
        try:
            raw = custom_course_llm.complete_json(
                system, f"请生成第 {day} 天的讲义", temperature=0.3
            )
            normalized = normalize_lesson(raw)
        except (QuotaExceededError, UsageAccountingError):
            self._release_ready_claim(db, row_id, user_id, version, token)
            raise
        except Exception as e:  # noqa: BLE001
            self._release_ready_claim(db, row_id, user_id, version, token)
            if isinstance(e, CustomCourseError):
                raise
            logger.warning("讲义整单重生成失败: %s", type(e).__name__)
            raise llm_failed("模型调用失败，请稍后重试") from None

        with atomic_write(db, user_id):
            row = lock_result(db, CustomCourseLesson, row_id, user_id, version, token, status=LESSON_READY)
            if row is None:
                raise conflict("讲义已变化，请刷新")
            row.execution_token = None
            course = self._require_course(db, user_id, course_id)
            row.lesson_markdown = normalized["lesson_markdown"]
            row.knowledge_points = normalized["knowledge_points"]
            row.quiz = normalized["quiz"]
            row.quiz_spares = normalized["quiz_spares"]
            row.raw_llm_output = json.dumps(raw, ensure_ascii=False)
            row.error_message = ""
            self._clear_lesson_ai_review(row)
            repo.save_lesson(row)
            repo.delete_day_recalls(user_id, course_id, day)

            self._reset_day_quiz(repo, user_id, course_id, day)
            if course.status == STATUS_COMPLETED:
                course.status = STATUS_ACTIVE
                repo.save_course(course)

            self._rebuild_lesson_chunks(
                repo, user_id, course_id, day, row.lesson_markdown, row.quiz
            )
        return self._lesson_response(db, user_id, course, row)

    @staticmethod
    def _release_ready_claim(db, row_id, user_id, version, token):
        row = lock_result(db, CustomCourseLesson, row_id, user_id, version, token, status=LESSON_READY)
        if row is not None:
            row.execution_token = None
            commit(db)
        else:
            db.rollback()

    def _reset_day_quiz(
        self,
        repo: CustomCourseRepository,
        user_id: str,
        course_id: int,
        day: int,
    ) -> None:
        """题目已变时清空该天成绩；``studied_at`` 由 upsert 的部分更新自动保留。"""
        prev = repo.get_progress_day(user_id, course_id, day)
        if prev is None:
            return
        repo.upsert_progress(
            {
                "user_id": user_id,
                "course_id": course_id,
                "day": day,
                "quiz_score": None,
                "quiz_total": QUIZ_TOTAL,
                "quiz_taken": False,
                "passed": False,
                "answers": [],
            }
        )

    def _rebuild_lesson_chunks(
        self,
        repo: CustomCourseRepository,
        user_id: str,
        course_id: int,
        day: int,
        markdown: str,
        quiz: list,
    ) -> None:
        chunk_rows = [
            CustomCourseChunk(
                course_id=course_id,
                user_id=user_id,
                origin=b["origin"],
                day=b["day"],
                section_type=b["section_type"],
                seq=b["seq"],
                title=b["title"],
                content=b["content"],
                anchor=b["anchor"],
                char_count=len(b["content"]),
            )
            for b in chunk_lesson(day, markdown, quiz)
        ]
        repo.upsert_chunks(user_id, course_id, chunk_rows)
        custom_course_retriever.invalidate(user_id, course_id)

    # ==================== 小测 ====================

    def get_quiz(self, db: Session, user_id: str, course_id: int, day: int) -> dict:
        """取某天小测（无答案）。讲义须 ready 且该天已解锁。"""
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_DRAFT:
            raise conflict("请先确认大纲")

        repo = CustomCourseRepository(db)
        derived = derive_progress(course.outline or {}, repo.list_progress(user_id, course_id), course.status)
        total = derived["total_days"]
        if not (1 <= day <= total) or day > derived["current_day"]:
            raise not_found()

        row = repo.get_lesson(user_id, course_id, day)
        if row is None or row.status != LESSON_READY:
            raise not_found()

        knowledge_points = [
            str(p).strip() for p in (row.knowledge_points or []) if str(p or "").strip()
        ]
        return {
            "course_id": course_id,
            "day": day,
            "total": len(row.quiz or []),
            "questions": [
                {
                    "index": i,
                    "question": q.get("question", ""),
                    "options": q.get("options", []),
                    "knowledge_point": (
                        knowledge_points[i - 1] if i - 1 < len(knowledge_points) else ""
                    ),
                }
                for i, q in enumerate(row.quiz or [], start=1)
            ],
        }

    @serialized_write
    def submit_quiz(
        self, db: Session, user_id: str, course_id: int, day: int, answers: list[dict]
    ) -> dict:
        """
        判分并落进度。``passed = score >= PASS_SCORE``（2/3）。

        - 答错题写入 ``wrong_questions``（``module=自定义课程``）；落库失败不推翻本次判分；
        - 答对题写入 ``custom_course_recall``（本地 +7 天）；落库失败同样不推翻本次判分；
        - 已通过的天的 ``passed`` 不回退（避免 completed 后成绩回退）；
        - 最后一天通过 → 课程 ``completed``。
        """
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_DRAFT:
            raise conflict("请先确认大纲")

        repo = CustomCourseRepository(db)
        progress_rows = repo.list_progress(user_id, course_id)
        derived = derive_progress(course.outline or {}, progress_rows, course.status)
        total_days = derived["total_days"]
        if not (1 <= day <= total_days) or day > derived["current_day"]:
            raise not_found()

        row = repo.get_lesson(user_id, course_id, day)
        if row is None or row.status != LESSON_READY:
            raise not_found()

        given_by_index = {
            int(a.get("question_index", 0)): (a.get("answer") or "").strip().upper()
            for a in answers
        }
        items: list[dict] = []
        score = 0
        for i, q in enumerate(row.quiz or [], start=1):
            correct_answer = str(q.get("answer") or "").strip().upper()
            given = given_by_index.get(i, "")
            correct = bool(given) and given == correct_answer
            if correct:
                score += 1
            items.append(
                {
                    "question_index": i,
                    "correct": correct,
                    "answer": correct_answer,
                    "explanation": q.get("explanation", ""),
                }
            )

        passed = score >= PASS_SCORE
        prev = repo.get_progress_day(user_id, course_id, day)
        previously_passed = bool(prev and prev.passed)
        # 已通过的天的 passed 不回退（completed 后重测不降级）
        stored_passed = passed or previously_passed

        repo.upsert_progress(
            {
                "user_id": user_id,
                "course_id": course_id,
                "day": day,
                "quiz_score": score,
                "quiz_total": len(row.quiz or []),
                "quiz_taken": True,
                "passed": stored_passed,
                "answers": [
                    {"question_index": k, "answer": v} for k, v in sorted(given_by_index.items())
                ],
                "studied_at": (prev.studied_at if prev and prev.studied_at else datetime.utcnow()),
            }
        )

        if passed and day == total_days and course.status != STATUS_COMPLETED:
            course.status = STATUS_COMPLETED
            repo.save_course(course)

        try:
            with db.begin_nested():
                self._persist_wrong_answers(
                    db,
                    user_id,
                    course_id,
                    day,
                    row.quiz or [],
                    given_by_index,
                    items,
                )
        except Exception as e:  # noqa: BLE001
            logger.warning("自定义课错题落库失败（判分结果仍返回）: %s", type(e).__name__)

        try:
            with db.begin_nested():
                self._persist_quiz_recalls(
                    db,
                    user_id,
                    course_id,
                    day,
                    row.quiz or [],
                    items,
                )
        except Exception as e:  # noqa: BLE001
            logger.warning("自定义课答对题召回落库失败（判分结果仍返回）: %s", type(e).__name__)

        try:
            with db.begin_nested():
                self._replace_missed_with_spares(
                    db, row, items, passed=passed, previously_passed=previously_passed
                )
        except Exception as e:  # noqa: BLE001
            logger.warning("自定义课换备用题失败（判分结果仍返回）: %s", type(e).__name__)

        refreshed = derive_progress(
            course.outline or {}, repo.list_progress(user_id, course_id), course.status
        )
        return {
            "course_id": course_id,
            "day": day,
            "score": score,
            "total": len(row.quiz or []),
            "passed": passed,
            "first_pass": passed and not previously_passed,
            "items": items,
            "current_day": refreshed["current_day"],
            "max_unlocked_day": refreshed["max_unlocked_day"],
        }

    @staticmethod
    def _replace_missed_with_spares(
        db: Session,
        row: CustomCourseLesson,
        items: list[dict],
        *,
        passed: bool,
        previously_passed: bool,
    ) -> None:
        """未通过且此前也未通过时，只把做错的位置换成尚未用过的备用题。

        必须在错题与召回落库之后调用：这两处持有 ``row.quiz`` 的同一引用，
        先改题会把新题写进错题本。备用用尽则该位保持原题。
        """
        if passed or previously_passed:
            return
        quiz = [dict(q) if isinstance(q, dict) else q for q in (row.quiz or [])]
        spares = list(row.quiz_spares or [])
        changed = False
        for item in items:
            if item.get("correct") is not False:
                continue
            idx = int(item.get("question_index") or 0) - 1
            if idx < 0 or idx >= len(quiz) or idx >= len(spares):
                continue
            spare = spares[idx]
            if not isinstance(spare, dict) or not str(spare.get("question") or "").strip():
                continue
            quiz[idx] = dict(spare)
            spares[idx] = None
            changed = True
        if not changed:
            return
        row.quiz = quiz
        row.quiz_spares = spares
        CustomCourseRepository(db).save_lesson(row)

    @staticmethod
    def _persist_wrong_answers(
        db: Session,
        user_id: str,
        course_id: int,
        day: int,
        quiz: list,
        given_by_index: dict[int, str],
        items: list[dict],
    ) -> int:
        """把判错的小测题写入错题本。返回写入条数。落库失败由调用方捕获。"""
        repo = WrongQuestionRepository(db)
        written = 0
        for item in items:
            if item.get("correct"):
                continue
            idx = int(item.get("question_index") or 0)
            question = next(
                (q for i, q in enumerate(quiz, start=1) if i == idx),
                None,
            )
            if not question:
                continue
            repo.create(
                {
                    "question": str(question.get("question") or ""),
                    "user_answer": given_by_index.get(idx, ""),
                    "correct_answer": str(item.get("answer") or ""),
                    "module": WRONG_QUESTION_MODULE,
                    "error_reason": "知识点不熟",
                    "analysis": str(item.get("explanation") or ""),
                    "avoidance_tip": str(item.get("explanation") or ""),
                    "correct_method": str(item.get("explanation") or ""),
                    "knowledge_point": f"Day {day}",
                    "secondary_error_reasons": [],
                    "similar_training": {
                        "course_id": course_id,
                        "day": day,
                        "source": "自定义课程小测",
                    },
                    "next_review_date": _next_learning_review_date(),
                    "mastery_level": 0,
                    "user_id": user_id,
                }
            )
            written += 1
        return written

    @staticmethod
    def _persist_quiz_recalls(
        db: Session,
        user_id: str,
        course_id: int,
        day: int,
        quiz: list,
        items: list[dict],
    ) -> None:
        """按本次对错更新召回行。落库失败由调用方捕获，不推翻判分。"""
        today = _today_iso()
        due = _shift_iso(today, _RECALL_INITIAL_INTERVAL)
        outcomes: list[dict] = []
        for item in items:
            idx = int(item.get("question_index") or 0)
            question = next(
                (q for i, q in enumerate(quiz, start=1) if i == idx),
                None,
            )
            outcomes.append(
                {
                    "question_index": idx,
                    "correct": bool(item.get("correct")),
                    "question": str((question or {}).get("question") or ""),
                    "answer": str(item.get("answer") or ""),
                }
            )
        CustomCourseRepository(db).apply_quiz_recalls(
            user_id,
            course_id,
            day,
            outcomes,
            today,
            due,
            _RECALL_INITIAL_INTERVAL,
        )

    def list_due_recalls(
        self,
        db: Session,
        user_id: str,
        as_of: str,
        course_id: int | None = None,
    ) -> dict:
        """
        只读：``pending`` 且 ``due_date <= as_of``，按课汇总并带题目快照。

        不在这里改到期日。``today_service`` 只用 ``courses[].count``。
        """
        rows = CustomCourseRepository(db).list_due_recalls(user_id, as_of, course_id)
        grouped: dict[int, list[dict]] = {}
        order: list[int] = []
        for row in rows:
            if row.course_id not in grouped:
                order.append(row.course_id)
                grouped[row.course_id] = []
            grouped[row.course_id].append(self._recall_view(row))
        return {
            "courses": [
                {
                    "course_id": cid,
                    "count": len(grouped[cid]),
                    "items": grouped[cid],
                }
                for cid in order
            ]
        }

    def list_course_recalls(self, db: Session, user_id: str, course_id: int) -> dict:
        """本课已到期的 pending 行。只读，非属主 404。"""
        self._require_course(db, user_id, course_id)
        grouped = self.list_due_recalls(db, user_id, _today_iso(), course_id)
        items = grouped["courses"][0]["items"] if grouped["courses"] else []
        return {"course_id": course_id, "items": items}

    @serialized_write
    def complete_recall(
        self,
        db: Session,
        user_id: str,
        course_id: int,
        recall_id: int,
        remembered: bool,
    ) -> dict:
        """
        记一笔召回结果。非属主或不是 pending 行 → 404。

        还记得：1→7，7→15，15→30，30→done（不再排下一次）。
        没记住：到期日改为本地明天，间隔为 1，仍是 pending。
        """
        self._require_course(db, user_id, course_id)
        repo = CustomCourseRepository(db)
        row = repo.get_recall(user_id, course_id, recall_id)
        if row is None or row.status != RECALL_STATUS_PENDING:
            raise not_found()

        as_of = _today_iso()
        if row.due_date > as_of:
            return self._recall_view(row)
        if remembered:
            nxt = _next_remembered_interval(row.interval_days)
            if nxt is None:
                row.status = RECALL_STATUS_DONE
            else:
                row.interval_days = nxt
                row.due_date = _shift_iso(as_of, nxt)
                row.status = RECALL_STATUS_PENDING
        else:
            row.interval_days = 1
            row.due_date = _shift_iso(as_of, 1)
            row.status = RECALL_STATUS_PENDING
        repo.save_recall(row)
        return self._recall_view(row)

    @staticmethod
    def _recall_view(row) -> dict:
        """召回行的对外快照（不含 user_id）。"""
        return {
            "id": row.id,
            "course_id": row.course_id,
            "day": row.day,
            "question_index": row.question_index,
            "question": row.question,
            "answer": row.answer,
            "due_date": row.due_date,
            "interval_days": row.interval_days,
            "status": row.status,
        }

    # ==================== 问答 ====================

    def prepare_ask(
        self, db: Session, user_id: str, course_id: int, question: str
    ) -> dict:
        """
        构造问答上下文（纯数据，**无 ORM 对象**）。

        API 必须在本方法返回后关闭 Session，再迭代流式生成器。
        """
        course = self._require_course(db, user_id, course_id)
        if course.status == STATUS_DRAFT:
            raise conflict("请先确认大纲")

        repo = CustomCourseRepository(db)
        derived = derive_progress(course.outline or {}, repo.list_progress(user_id, course_id), course.status)

        hits = custom_course_retriever.search(
            db, question, user_id, course_id, top_k=5, sections=SEARCHABLE_SECTIONS
        )
        budget = getattr(settings, "ai_learning_max_context_chars", None) or _ASK_FALLBACK_BUDGET
        knowledge_block = self._build_ask_block(hits, budget)

        outline_titles = "\n".join(
            f"Day {d.get('day')}: {d.get('title', '')}"
            for d in (course.outline or {}).get("days") or []
        )
        sources = [
            {
                "chunk_id": h["chunk_id"],
                "day": h["day"],
                "title": h["title"],
                "section_type": h["section_type"],
                "score": h["score"],
                "truncated": False,
            }
            for h in hits
        ]
        return {
            "title": course.title,
            "source_mode": course.source_mode,
            "current_day": derived["current_day"],
            "total_days": derived["total_days"],
            "outline_titles": outline_titles,
            "knowledge_block": knowledge_block,
            "sources": sources,
        }

    def _build_ask_block(self, hits: list[dict], budget: int) -> str:
        """把检索结果拼成注入 prompt 的知识块（受预算约束）。"""
        if not hits:
            return "（本次未检索到本课资料/讲义内容，请明确告知学习者「本课资料/讲义里没有」。）"
        lines = ["【检索到的本课资料】"]
        used = 0
        for i, h in enumerate(hits, start=1):
            label = f"Day {h['day']} · {h['title']}" if h["day"] else h["title"]
            body = h["content"]
            if used + len(body) > budget:
                remaining = budget - used
                if remaining < 200:
                    break
                body = body[:remaining] + "\n…（因上下文预算已截断）"
            used += len(body)
            lines.append(f"[资料{i} | 来源：{label}]\n{body}")
        return "\n\n".join(lines)


# 全局服务单例
custom_course_service = CustomCourseService()
