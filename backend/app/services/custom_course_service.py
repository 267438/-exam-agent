"""
自定义课程服务：编排课程生命周期、按天讲义生成、小测判分与本课问答。

职责边界：
- 不直接调用 LLM 之外的 IO；所有落库经 repository。
- 生成类操作先调 LLM、后落库；失败不留脏草稿。
- 小测判分**不**写 ``wrong_questions``（本模块与平台课刻意区分）。
- 流式问答：``prepare_ask`` 返回纯数据 dict，API 关闭 Session 后再迭代生成器。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.custom_course import (
    CustomCourse,
    CustomCourseChunk,
    CustomCourseLesson,
    CustomCourseMaterial,
)
from app.prompts.custom_course_lesson_prompt import LESSON_PROMPT
from app.prompts.custom_course_outline_prompt import OUTLINE_PROMPT
from app.repositories.custom_course_repository import CustomCourseRepository
from app.services.custom_course_chunker import chunk_lesson, chunk_material
from app.services.custom_course_constants import (
    DEFAULT_DAILY_MINUTES,
    DEFAULT_LEVEL,
    GENERATING_TIMEOUT_SECONDS,
    LESSON_FAILED,
    LESSON_GENERATING,
    LESSON_MATERIAL_BUDGET,
    LESSON_READY,
    OUTLINE_MATERIAL_BUDGET,
    PASS_SCORE,
    QUIZ_TOTAL,
    SEARCHABLE_SECTIONS,
    SOURCE_MATERIALS,
    STATUS_ACTIVE,
    STATUS_COMPLETED,
    STATUS_DRAFT,
)
from app.services import custom_course_llm
from app.services.custom_course_errors import (
    CustomCourseError,
    conflict,
    llm_failed,
    not_found,
)
from app.services.custom_course_llm import render
from app.services.custom_course_retriever import custom_course_retriever
from app.services.custom_course_validate import (
    derive_progress,
    normalize_lesson,
    normalize_outline,
    validate_create_payload,
)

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

    def _material_blocks(self, materials: list[CustomCourseMaterial]) -> list[str]:
        """把已落库资料切成块文本（用于大纲 / 讲义生成时注入）。"""
        blocks: list[str] = []
        for m in materials:
            for b in chunk_material(m.name, m.content):
                blocks.append(b["content"])
        return blocks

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
        material_blocks: list[str],
    ) -> tuple[dict, dict]:
        """调用 LLM 生成并归一化大纲，返回 ``(原始 JSON, 归一化大纲)``。"""
        excerpts = self._join_blocks(material_blocks, OUTLINE_MATERIAL_BUDGET) or "（无资料）"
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
        raw = self._complete_outline_json(system, topic)
        outline = normalize_outline(raw, target_days)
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
            return custom_course_llm.complete_json(system, topic, temperature=0.3)
        except Exception as e:  # noqa: BLE001
            if isinstance(e, CustomCourseError):
                raise
            logger.exception("自定义课程大纲生成失败: %s", e)
            raise llm_failed(str(e)) from e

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
        """讲义视图：剥离 quiz 的 answer / explanation。"""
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
        }

    # ==================== 课程生命周期 ====================

    def create_course(self, db: Session, user_id: str, payload) -> CustomCourse:
        """
        创建课程并生成大纲（status=draft）。

        先调 LLM 生成大纲，**成功后才落库**；失败则不留草稿行。
        """
        validate_create_payload(payload)

        materials = list(getattr(payload, "materials", None) or [])
        source_mode = SOURCE_MATERIALS if materials else "llm"

        # 选填自由文本：先收敛（None → ""），再同时供 prompt 与落库使用（见 _text_or_empty）
        description = self._text_or_empty(getattr(payload, "description", None))
        learner_identity = self._text_or_empty(getattr(payload, "learner_identity", None))

        # 大纲阶段在内存中切块，用于构造资料节选
        memory_blocks: list[str] = []
        for m in materials:
            for b in chunk_material(m.name, m.text):
                memory_blocks.append(b["content"])

        raw, outline = self._generate_outline(
            topic=getattr(payload, "topic", "").strip(),
            level=getattr(payload, "level", None),
            target_days=getattr(payload, "target_days", None),
            daily_minutes=getattr(payload, "daily_minutes", None),
            description=description,
            learner_identity=learner_identity,
            source_mode=source_mode,
            material_blocks=memory_blocks,
        )

        repo = CustomCourseRepository(db)
        row = CustomCourse(
            user_id=user_id,
            topic=getattr(payload, "topic", "").strip(),
            title=outline["title"],
            level=getattr(payload, "level", None) or DEFAULT_LEVEL,
            target_days=getattr(payload, "target_days", None),
            daily_minutes=getattr(payload, "daily_minutes", None),
            description=description,
            learner_identity=learner_identity,
            source_mode=source_mode,
            status=STATUS_DRAFT,
            outline=outline,
            assumptions=outline.get("assumptions") or [],
            follow_up_question=outline.get("follow_up_question") or "",
            raw_outline_llm=json.dumps(raw, ensure_ascii=False),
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
        return row

    def regenerate_outline(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """重新生成大纲（仅 draft）。失败保留旧大纲。"""
        course = self._require_course(db, user_id, course_id)
        if course.status != STATUS_DRAFT:
            raise conflict("课程已确认，不能重新生成大纲")

        repo = CustomCourseRepository(db)
        materials = repo.list_materials(user_id, course_id)
        raw, outline = self._generate_outline(
            topic=course.topic,
            level=course.level,
            target_days=course.target_days,
            daily_minutes=course.daily_minutes,
            # 回放已存的选填文本，否则重新生成会把用户填的说明丢掉
            description=course.description or "",
            learner_identity=course.learner_identity or "",
            source_mode=course.source_mode,
            material_blocks=self._material_blocks(materials),
        )

        course.title = outline["title"]
        course.outline = outline
        course.assumptions = outline.get("assumptions") or []
        course.follow_up_question = outline.get("follow_up_question") or ""
        course.raw_outline_llm = json.dumps(raw, ensure_ascii=False)
        repo.save_course(course)
        return course

    def confirm(self, db: Session, user_id: str, course_id: int) -> CustomCourse:
        """确认开课（draft → active）。不预生成 Day 1 讲义。"""
        course = self._require_course(db, user_id, course_id)
        if course.status != STATUS_DRAFT:
            raise conflict("课程已确认")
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
            **derived,
        }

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

    def get_or_create_lesson(
        self, db: Session, user_id: str, course_id: int, day: int
    ) -> dict:
        """
        读或同步生成某天讲义。返回的 quiz **不含答案**。

        锁定期（``day > current_day``）与越界天一律 404。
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

        # 已有 ready：直接返回并确保进度行存在
        if row is not None and row.status == LESSON_READY:
            self._ensure_progress_row(db, user_id, course_id, day, studied=True)
            return self._lesson_view(course, row)

        # 已有 generating 且未超时：提示轮询
        if row is not None and row.status == LESSON_GENERATING:
            if not self._is_stale(row):
                raise conflict("正在生成当天讲义", code="generating")
            # 超时残留：接管重试
            row.status = LESSON_GENERATING
            row.generating_started_at = datetime.utcnow()
            row.error_message = ""
            repo.save_lesson(row)

        if row is None:
            try:
                row = repo.add_lesson(
                    CustomCourseLesson(
                        course_id=course_id,
                        user_id=user_id,
                        day=day,
                        status=LESSON_GENERATING,
                        lesson_markdown="",
                        knowledge_points=[],
                        quiz=[],
                        raw_llm_output="",
                        error_message="",
                        generating_started_at=datetime.utcnow(),
                    )
                )
            except IntegrityError:
                # 并发插入：回滚后重读，按 ready / generating / failed 分流
                db.rollback()
                row = repo.get_lesson(user_id, course_id, day)
                if row is None:
                    raise llm_failed("讲义生成失败，请重试")
                if row.status == LESSON_READY:
                    self._ensure_progress_row(db, user_id, course_id, day, studied=True)
                    return self._lesson_view(course, row)
                if row.status == LESSON_GENERATING and not self._is_stale(row):
                    raise conflict("正在生成当天讲义", code="generating")
                row.status = LESSON_GENERATING
                row.generating_started_at = datetime.utcnow()
                row.error_message = ""
                repo.save_lesson(row)
        elif row.status == LESSON_FAILED:
            row.status = LESSON_GENERATING
            row.generating_started_at = datetime.utcnow()
            row.error_message = ""
            repo.save_lesson(row)

        # 生成讲义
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
        hits = custom_course_retriever.search(
            db, query, user_id, course_id, top_k=5, sections=("material",)
        )
        excerpts = self._join_blocks([h["content"] for h in hits], LESSON_MATERIAL_BUDGET) or "（无资料）"

        system = render(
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

        try:
            raw = custom_course_llm.complete_json(
                system, f"请生成第 {day} 天的讲义", temperature=0.3
            )
            normalized = normalize_lesson(raw)
        except Exception as e:  # noqa: BLE001
            row.status = LESSON_FAILED
            row.error_message = str(e)
            repo.save_lesson(row)
            if isinstance(e, CustomCourseError):
                raise
            raise llm_failed(str(e))

        row.status = LESSON_READY
        row.lesson_markdown = normalized["lesson_markdown"]
        row.knowledge_points = normalized["knowledge_points"]
        row.quiz = normalized["quiz"]
        row.raw_llm_output = json.dumps(raw, ensure_ascii=False)
        row.error_message = ""
        row.generating_started_at = None
        repo.save_lesson(row)

        # 切块入库并失效检索桶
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
            for b in chunk_lesson(day, row.lesson_markdown, row.quiz)
        ]
        repo.upsert_chunks(user_id, course_id, chunk_rows)
        custom_course_retriever.invalidate(user_id, course_id)

        self._ensure_progress_row(db, user_id, course_id, day, studied=True)
        return self._lesson_view(course, row)

    @staticmethod
    def _is_stale(row: CustomCourseLesson) -> bool:
        """``generating`` 是否已超时（崩溃残留）。"""
        started = row.generating_started_at
        if started is None:
            return True
        return (datetime.utcnow() - started).total_seconds() > GENERATING_TIMEOUT_SECONDS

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

        return {
            "course_id": course_id,
            "day": day,
            "total": len(row.quiz or []),
            "questions": [
                {"index": i, "question": q.get("question", ""), "options": q.get("options", [])}
                for i, q in enumerate(row.quiz or [], start=1)
            ],
        }

    def submit_quiz(
        self, db: Session, user_id: str, course_id: int, day: int, answers: list[dict]
    ) -> dict:
        """
        判分并落进度。``passed = score >= PASS_SCORE``（2/3）。

        - 不写 ``wrong_questions``；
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
        # 已通过的天的 passed 不回退（completed 后重测不降级）
        stored_passed = passed or bool(prev and prev.passed)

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

        refreshed = derive_progress(
            course.outline or {}, repo.list_progress(user_id, course_id), course.status
        )
        return {
            "course_id": course_id,
            "day": day,
            "score": score,
            "total": len(row.quiz or []),
            "passed": passed,
            "items": items,
            "current_day": refreshed["current_day"],
            "max_unlocked_day": refreshed["max_unlocked_day"],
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
