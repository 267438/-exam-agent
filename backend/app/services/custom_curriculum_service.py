"""自定义课程服务：生成按天课表 → 当天课文 → 交小测/练习 → 达标翻页。

与「Agent 学习轨道」（``learning_progress_service``）**解耦**：那一套管固定的
8 天「修本仓库 Agent」课程、进度存在 ``docs/ai-learning/progress.json``、验收要真跑命令；
本模块管用户任意科目（如「学 Java」），数据落在 SQLite 的
``custom_curricula`` / ``custom_curriculum_days``，练习关用「提交练习文本」替代仓库验收。

分层约束（与既有模块一致）：

- Agent / runtime **不碰数据库、不改 current_day**；状态机只在本层。
- API 层只做 HTTP 适配（404 / 400 / 409 映射）。
- 生成课表**不走** ``PlanningAgent``：那条链路面向考公自由文本，不返回可解析 JSON。
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.models.learning import (
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
    CustomCurriculumDayModel,
    CustomCurriculumModel,
)
from app.prompts.custom_curriculum_prompt import (
    CURRICULUM_OUTLINE_PROMPT,
    DAY_LESSON_PROMPT,
    build_lesson_user_message,
    build_outline_user_message,
)
from app.repositories.custom_curriculum_repository import CustomCurriculumRepository
from app.schemas.custom_learning_schema import CustomGenerateRequest
from app.services.learning_progress_service import QUIZ_MIN_ANSWERS, split_quiz_answers
from app.services.llm_service import LLMError, llm_service

# 模块名：同时作为 ``TASK_TEMPERATURE`` 的键
MODULE_NAME = "自定义课程"

# 练习文本下限：防止点一下空过关
MIN_PRACTICE_CHARS = 10

_FENCE_RE = re.compile(r"^```[A-Za-z0-9_+-]*\s*")


# --------------------------------------------------------------------------- #
# 异常
# --------------------------------------------------------------------------- #
class CurriculumNotFound(Exception):
    """该用户没有激活的自定义课程（API 层转 404）。"""


class ProgressError(Exception):
    """请求本身不合法，或课程状态不允许该操作（API 层转 400）。"""


class GateNotPassed(Exception):
    """两关未过，禁止翻页（API 层转 409，且**不改** current_day）。"""

    def __init__(self, missing: list[str], current_day: int):
        self.missing = missing
        self.current_day = current_day
        super().__init__(f"Day {current_day} 还不能翻页：" + "；".join(missing))


class OutlineError(Exception):
    """模型输出的大纲无法解析 / 不符合结构。"""


# --------------------------------------------------------------------------- #
# 大纲校验模型
# --------------------------------------------------------------------------- #
class OutlineQuizItem(BaseModel):
    """一道小测题。"""

    q: str = ""
    hint: str = ""


class OutlineDay(BaseModel):
    """大纲里的一天。"""

    day: int
    title: str = ""
    objectives: list[str] = Field(default_factory=list)
    focus: str = ""
    gate: str = ""
    quiz: list[OutlineQuizItem] = Field(default_factory=list)
    practice: str = ""


class Outline(BaseModel):
    """整份大纲。"""

    title: str = ""
    topic: str = ""
    total_days: int = 0
    days: list[OutlineDay] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 解析与校验
# --------------------------------------------------------------------------- #
def _extract_json(text: str) -> dict:
    """从模型输出里取出 JSON 对象：支持 ```json 围栏，也容忍前后的解释文字。"""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = _FENCE_RE.sub("", raw, count=1)
        raw = re.sub(r"\s*```\s*$", "", raw).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise OutlineError("输出里找不到 JSON 对象")
    candidate = raw[start : end + 1]
    try:
        data = json.loads(candidate)
    except (json.JSONDecodeError, TypeError) as exc:
        raise OutlineError(f"JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise OutlineError("JSON 顶层必须是对象")
    return data


def _validate_outline(data: dict, total_days: int) -> Outline:
    """Pydantic 结构校验 + 课程语义校验（天数、编号、题量）。"""
    try:
        outline = Outline.model_validate(data)
    except ValidationError as exc:
        raise OutlineError(f"字段校验失败：{exc.errors()[:3]}") from exc

    if len(outline.days) != total_days:
        raise OutlineError(f"天数不符：要求 {total_days} 天，实际 {len(outline.days)} 天")

    seen: set[int] = set()
    for item in outline.days:
        if not (1 <= item.day <= total_days):
            raise OutlineError(f"Day 编号越界：{item.day}")
        if item.day in seen:
            raise OutlineError(f"Day 编号重复：{item.day}")
        seen.add(item.day)
        if len(item.quiz) < QUIZ_MIN_ANSWERS:
            raise OutlineError(f"Day {item.day} 小测不足 {QUIZ_MIN_ANSWERS} 题")
        if any(not str(q.q).strip() for q in item.quiz):
            raise OutlineError(f"Day {item.day} 存在空题目")
    return outline


def _day_to_fields(item: OutlineDay) -> dict:
    """大纲天 → 仓储层可写字段。"""
    return {
        "day": item.day,
        "title": item.title or f"Day {item.day}",
        "focus": item.focus,
        "gate": item.gate,
        "objectives": [str(o) for o in item.objectives],
        "quiz": [{"q": str(q.q).strip(), "hint": str(q.hint)} for q in item.quiz],
        "practice": item.practice,
    }


# --------------------------------------------------------------------------- #
# 生成
# --------------------------------------------------------------------------- #
def _call_outline_llm(user_message: str) -> str:
    """调一次模型拿大纲原文。"""
    return llm_service.chat_completion(
        [
            {"role": "system", "content": CURRICULUM_OUTLINE_PROMPT},
            {"role": "user", "content": user_message},
        ],
        module=MODULE_NAME,
    )


def request_outline(request: CustomGenerateRequest) -> Outline:
    """生成并校验大纲；失败时带错误**再调一次**，两次都失败抛 ``LLMError``。"""
    user_message = build_outline_user_message(
        topic=request.topic,
        level=request.level,
        total_days=request.total_days,
        daily_hours=request.daily_hours,
        user_request=request.user_request,
    )
    raw = _call_outline_llm(user_message)
    try:
        return _validate_outline(_extract_json(raw), request.total_days)
    except OutlineError as exc:
        first_error = exc

    repair_message = (
        f"{user_message}\n\n"
        "上次输出无法解析。请**只**返回修正后的 JSON 对象，不要任何解释。\n"
        f"校验错误：{first_error}\n"
        "上次输出如下：\n"
        f"{raw}"
    )
    raw_retry = _call_outline_llm(repair_message)
    try:
        return _validate_outline(_extract_json(raw_retry), request.total_days)
    except OutlineError as exc:
        raise LLMError(
            "课程生成结果无法解析，请重试",
            detail=f"两次解析均失败：{first_error} | {exc}",
        ) from exc


def _generate_lesson(curriculum: CustomCurriculumModel, day_row: CustomCurriculumDayModel) -> str:
    """调模型写某天课文（Markdown）。"""
    user_message = build_lesson_user_message(
        day=day_row.day,
        title=day_row.title or f"Day {day_row.day}",
        objectives=day_row.objectives,
        focus=day_row.focus,
        gate=day_row.gate,
        quiz=day_row.quiz,
        practice=day_row.practice_prompt,
    )
    return llm_service.chat_completion(
        [
            {"role": "system", "content": DAY_LESSON_PROMPT},
            {"role": "user", "content": user_message},
        ],
        module=MODULE_NAME,
    )


def _ensure_lesson(
    db: Session, curriculum: CustomCurriculumModel, day: int
) -> tuple[CustomCurriculumDayModel | None, bool]:
    """确保第 day 天有课文：已有则直接返回，否则懒生成并落库。

    Returns:
        ``(当天记录, 本次是否新生成)``
    """
    repo = CustomCurriculumRepository(db)
    day_row = repo.get_day(curriculum.id, day)
    if day_row is None:
        return None, False
    if (day_row.lesson_markdown or "").strip():
        return day_row, False
    content = _generate_lesson(curriculum, day_row)
    day_row = repo.save_day_lesson(curriculum.id, day, content)
    return day_row, True


def generate(db: Session, request: CustomGenerateRequest) -> dict:
    """生成一份课表并落库；立刻写好 Day 1 课文，返回进度响应。"""
    topic = (request.topic or "").strip()
    if not topic:
        raise ValueError("科目不能为空")

    outline = request_outline(request)
    repo = CustomCurriculumRepository(db)
    curriculum = repo.create_with_days(
        request.user_id,
        {
            "topic": topic,
            "title": outline.title or f"{topic} · {request.total_days} 天课程",
            "level": request.level,
            "total_days": request.total_days,
            "daily_hours": request.daily_hours,
            "user_request": request.user_request,
        },
        [_day_to_fields(item) for item in outline.days],
    )
    day_row, created = _ensure_lesson(db, curriculum, curriculum.current_day)
    return to_progress_payload(curriculum, day_row, created=created)


# --------------------------------------------------------------------------- #
# 读取
# --------------------------------------------------------------------------- #
def _require_active(db: Session, user_id: str) -> CustomCurriculumModel:
    """取激活课程；没有则抛 ``CurriculumNotFound``。"""
    curriculum = CustomCurriculumRepository(db).get_active(user_id)
    if curriculum is None:
        raise CurriculumNotFound("当前没有自定义课程，请先生成一份")
    return curriculum


def _lesson_view(
    curriculum: CustomCurriculumModel,
    day_row: CustomCurriculumDayModel | None,
    created: bool,
) -> dict:
    """当天课文视图（与 Agent 课的 ``LessonPayload`` 同形）。"""
    day = day_row.day if day_row is not None else curriculum.current_day
    title = (day_row.title if day_row is not None else "") or f"Day {day}"
    content = (day_row.lesson_markdown if day_row is not None else "") or ""
    return {
        "day": day,
        "title": title,
        "path": f"custom://{curriculum.id}/day/{day}",
        "content": content,
        "exists": bool(content.strip()),
        "created": created,
    }


def to_progress_payload(
    curriculum: CustomCurriculumModel,
    day_row: CustomCurriculumDayModel | None,
    *,
    created: bool = False,
    advanced: bool = False,
) -> dict:
    """课程记录 → API / UI 共用的进度响应（对齐 ``LearningProgressResponse``）。"""
    lesson = None
    if not curriculum.is_finished:
        lesson = _lesson_view(curriculum, day_row, created)
    return {
        "curriculum_id": curriculum.id,
        "topic": curriculum.topic,
        "title": curriculum.title,
        "level": curriculum.level,
        "total_days": curriculum.total_days,
        "current_day": curriculum.current_day,
        "status": curriculum.status,
        "quiz_submitted": bool(curriculum.quiz_submitted),
        "practice_submitted": bool(curriculum.practice_submitted),
        "completed_days": list(curriculum.completed_days),
        "lesson": lesson,
        "advanced": advanced,
        "created_next": created,
    }


def get_current(db: Session, user_id: str = "default") -> dict:
    """读当前课指针与当天课文（缺正文则懒生成）。"""
    curriculum = _require_active(db, user_id)
    day_row: CustomCurriculumDayModel | None = None
    created = False
    if not curriculum.is_finished:
        day_row, created = _ensure_lesson(db, curriculum, curriculum.current_day)
    return to_progress_payload(curriculum, day_row, created=created)


def list_curricula(db: Session, user_id: str = "default") -> list[dict]:
    """按用户列出全部课程（摘要，最新的在前）。"""
    return [row.to_summary() for row in CustomCurriculumRepository(db).list_by_user(user_id)]


def activate(db: Session, user_id: str, curriculum_id: int) -> dict:
    """切换激活课程，返回目标课程摘要。"""
    row = CustomCurriculumRepository(db).activate(user_id, curriculum_id)
    if row is None:
        raise CurriculumNotFound(f"课程不存在：{curriculum_id}")
    return row.to_summary()


# --------------------------------------------------------------------------- #
# 小测 / 练习
# --------------------------------------------------------------------------- #
def _require_quiz_answers(text: str) -> str:
    """校验至少 3 题作答（复用 Agent 课的拆题规则，不重复实现）。"""
    cleaned = (text or "").strip()
    if not cleaned:
        raise ProgressError("小测作答不能为空")
    parts = split_quiz_answers(cleaned)
    if len(parts) < QUIZ_MIN_ANSWERS:
        raise ProgressError(
            f"小测至少作答 {QUIZ_MIN_ANSWERS} 题（用 1. 2. 3. 编号或空行分隔），"
            f"当前识别到 {len(parts)} 题"
        )
    return cleaned


def _require_not_finished(curriculum: CustomCurriculumModel, action: str) -> None:
    """已完成的课程不允许再提交 / 翻页。"""
    if curriculum.is_finished:
        raise ProgressError(f"课程已完成，无法{action}")


def submit_quiz(db: Session, user_id: str, answers: str) -> dict:
    """提交当天小测：落盘作答留痕并置 ``quiz_submitted=1``。"""
    curriculum = _require_active(db, user_id)
    _require_not_finished(curriculum, "提交小测")
    cleaned = _require_quiz_answers(answers)

    repo = CustomCurriculumRepository(db)
    day = curriculum.current_day
    repo.save_quiz(curriculum.id, day, cleaned)
    updated = repo.update_progress(curriculum.id, quiz_submitted=1) or curriculum
    return to_progress_payload(updated, repo.get_day(updated.id, day))


def submit_practice(db: Session, user_id: str, content: str) -> dict:
    """提交当天练习文本：落盘并置 ``practice_submitted=1``。"""
    curriculum = _require_active(db, user_id)
    _require_not_finished(curriculum, "提交练习")
    cleaned = (content or "").strip()
    if len(cleaned) < MIN_PRACTICE_CHARS:
        raise ProgressError(f"练习内容太短（至少 {MIN_PRACTICE_CHARS} 个字），请把实际练习结果贴上来")

    repo = CustomCurriculumRepository(db)
    day = curriculum.current_day
    repo.save_practice(curriculum.id, day, cleaned)
    updated = repo.update_progress(curriculum.id, practice_submitted=1) or curriculum
    return to_progress_payload(updated, repo.get_day(updated.id, day))


# --------------------------------------------------------------------------- #
# 门槛与翻页
# --------------------------------------------------------------------------- #
def gate_missing(curriculum: CustomCurriculumModel) -> list[str]:
    """返回未满足的门槛描述；空列表代表已达标。"""
    missing: list[str] = []
    if not curriculum.quiz_submitted:
        missing.append("小测未提交（quiz_submitted=false）")
    if not curriculum.practice_submitted:
        missing.append("练习未提交（practice_submitted=false）")
    return missing


def advance_if_ready(db: Session, user_id: str = "default") -> dict:
    """两关都过则翻页并返回下一天课文；未过抛 ``GateNotPassed``，**不改** current_day。"""
    curriculum = _require_active(db, user_id)
    _require_not_finished(curriculum, "继续翻页")

    missing = gate_missing(curriculum)
    if missing:
        raise GateNotPassed(missing, curriculum.current_day)

    repo = CustomCurriculumRepository(db)
    finished_day = curriculum.current_day
    completed = sorted(set(curriculum.completed_days) | {finished_day})
    next_day = finished_day + 1

    common = {"completed_days": completed, "quiz_submitted": 0, "practice_submitted": 0}
    if next_day > curriculum.total_days:
        updated = repo.update_progress(
            curriculum.id,
            **common,
            current_day=next_day,
            status=STATUS_COMPLETED,
        ) or curriculum
        return to_progress_payload(updated, None, advanced=True)

    updated = repo.update_progress(
        curriculum.id,
        **common,
        current_day=next_day,
        status=STATUS_IN_PROGRESS,
    ) or curriculum
    day_row, created = _ensure_lesson(db, updated, next_day)
    return to_progress_payload(updated, day_row, created=created, advanced=True)


# --------------------------------------------------------------------------- #
# 聊天注入指针
# --------------------------------------------------------------------------- #
def custom_day_note(db: Session | None, user_id: str = "default") -> str | None:
    """给聊天注入的短指针；无激活课程 / 无会话时返回 ``None``，不影响主链路。"""
    if db is None:
        return None
    try:
        curriculum = CustomCurriculumRepository(db).get_active(user_id)
    except Exception:  # noqa: BLE001 - 注入失败绝不能拖垮聊天
        return None
    if curriculum is None:
        return None

    if curriculum.is_finished:
        return (
            f"【当前自定义课程】《{curriculum.title}》已完成全部 {curriculum.total_days} 天，"
            "不要再把旧课文当成今天的作业。"
        )

    day_row = CustomCurriculumRepository(db).get_day(curriculum.id, curriculum.current_day)
    day_title = (day_row.title if day_row is not None else "") or curriculum.topic
    return (
        f"【当前自定义课程】《{curriculum.title}》Day {curriculum.current_day}：{day_title}，"
        f"状态 {STATUS_IN_PROGRESS}。辅导以这一天为准。"
    )
