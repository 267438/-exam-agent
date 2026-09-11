"""SQLAlchemy 模型：用户档案 / 学习计划 / 错题记录。

第一期刻意**不上关联表**：薄弱模块用 JSON 数组文本存在 ``user_profiles.weak_modules_json`` 里。
个人备考场景，薄弱模块是个位数量级，先保证「可演示」而不是「可扩展」。

三张表一次建齐，避免后续反复迁移。
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _load_int_list(raw: str | None) -> list[int]:
    """把 JSON 数组文本解析成整数列表，脏数据一律降级成空列表。"""
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    result: list[int] = []
    for item in data:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return result


def _dump_int_list(items: list[int] | None) -> str:
    """把整数列表序列化成 JSON 数组文本。"""
    return json.dumps([int(i) for i in (items or [])], ensure_ascii=False)


def _load_str_list(raw: str | None) -> list[str]:
    """把 JSON 数组文本解析成字符串列表，脏数据一律降级成空列表。"""
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data if str(item).strip()]


def _dump_str_list(items: list[str] | None) -> str:
    """把字符串列表序列化成 JSON 数组文本。"""
    return json.dumps([str(i) for i in (items or [])], ensure_ascii=False)


class UserProfileModel(Base):
    """用户档案（一期单用户，``user_id`` 固定 ``default``）。"""

    __tablename__ = "user_profiles"

    user_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment="用户标识")
    name: Mapped[str] = mapped_column(String(50), default="", comment="姓名")
    target_exam: Mapped[str] = mapped_column(String(100), default="", comment="目标考试")
    target_region: Mapped[str] = mapped_column(String(100), default="", comment="目标地区/岗位方向")
    current_stage: Mapped[str] = mapped_column(String(50), default="", comment="当前备考阶段")
    daily_study_hours: Mapped[float] = mapped_column(Float, default=0.0, comment="每日可学习时长")
    weak_modules_json: Mapped[str] = mapped_column(Text, default="[]", comment="薄弱模块 JSON 数组文本")
    exam_countdown_days: Mapped[int] = mapped_column(Integer, default=0, comment="距考试天数")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )

    @property
    def weak_modules(self) -> list[str]:
        """薄弱模块列表。"""
        return _load_str_list(self.weak_modules_json)

    def set_weak_modules(self, items: list[str] | None) -> None:
        """写入薄弱模块列表。"""
        self.weak_modules_json = _dump_str_list(items)

    def to_dict(self) -> dict:
        """转成可直接注入 Prompt 的字典。"""
        return {
            "user_id": self.user_id,
            "name": self.name,
            "target_exam": self.target_exam,
            "target_region": self.target_region,
            "current_stage": self.current_stage,
            "daily_study_hours": self.daily_study_hours,
            "weak_modules": self.weak_modules,
            "exam_countdown_days": self.exam_countdown_days,
        }


class StudyPlanModel(Base):
    """学习计划记录。"""

    __tablename__ = "study_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), default="default", index=True)
    plan_text: Mapped[str] = mapped_column(Text, default="", comment="计划正文")
    target_exam: Mapped[str] = mapped_column(String(100), default="")
    current_stage: Mapped[str] = mapped_column(String(50), default="")
    daily_study_hours: Mapped[float] = mapped_column(Float, default=0.0)
    weak_modules_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    @property
    def weak_modules(self) -> list[str]:
        """薄弱模块列表。"""
        return _load_str_list(self.weak_modules_json)

    def to_dict(self) -> dict:
        """转成字典（供聊天注入使用）。"""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "plan_text": self.plan_text,
            "target_exam": self.target_exam,
            "current_stage": self.current_stage,
            "daily_study_hours": self.daily_study_hours,
            "weak_modules": self.weak_modules,
            "created_at": self.created_at.isoformat() if self.created_at else "",
        }


class WrongQuestionModel(Base):
    """错题记录（含 LLM 分析结果）。"""

    __tablename__ = "wrong_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), default="default", index=True)
    question: Mapped[str] = mapped_column(Text, default="", comment="题目内容")
    user_answer: Mapped[str] = mapped_column(Text, default="", comment="用户答案")
    correct_answer: Mapped[str] = mapped_column(Text, default="", comment="正确答案")
    module: Mapped[str] = mapped_column(String(50), default="通用", comment="所属模块")
    error_type: Mapped[str] = mapped_column(String(50), default="未分类", comment="错误类型")
    analysis: Mapped[str] = mapped_column(Text, default="", comment="分析正文")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    def to_dict(self) -> dict:
        """转成字典（供聊天注入使用）。"""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "question": self.question,
            "user_answer": self.user_answer,
            "correct_answer": self.correct_answer,
            "module": self.module,
            "error_type": self.error_type,
            "analysis": self.analysis,
            "created_at": self.created_at.isoformat() if self.created_at else "",
        }


# --------------------------------------------------------------------------- #
# 自定义学习计划（用户输入科目 → LLM 生成按天课程 → 与 Agent 学习同形态的闭环）
#
# 与「Agent 学习轨道」（docs/ai-learning/progress.json + DAY_SPECS）**完全解耦**：
# 那一套专管「修本仓库 Agent 的 8 天课」，这里的课程内容在 SQLite 里，可任意科目。
# SQLite 无真布尔，一律用 Integer 0/1，与既有风格保持一致。
# --------------------------------------------------------------------------- #
STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"


class CustomCurriculumModel(Base):
    """一份自定义课程（同一 ``user_id`` 同时只有一份 ``is_active=1``）。"""

    __tablename__ = "custom_curricula"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), default="default", index=True)
    topic: Mapped[str] = mapped_column(String(80), default="", comment="用户输入科目，如 Java")
    title: Mapped[str] = mapped_column(String(200), default="", comment="模型起的课表标题")
    level: Mapped[str] = mapped_column(String(20), default="零基础", comment="零基础/入门/进阶")
    total_days: Mapped[int] = mapped_column(Integer, default=7, comment="课程总天数 3-14")
    daily_hours: Mapped[float] = mapped_column(Float, default=0.0, comment="每日建议时长")
    user_request: Mapped[str] = mapped_column(Text, default="", comment="原始诉求")
    status: Mapped[str] = mapped_column(String(20), default=STATUS_IN_PROGRESS)
    current_day: Mapped[int] = mapped_column(Integer, default=1, comment="从 1 起")
    quiz_submitted: Mapped[int] = mapped_column(Integer, default=0, comment="当天小测是否已交")
    practice_submitted: Mapped[int] = mapped_column(Integer, default=0, comment="当天练习是否已交")
    completed_days_json: Mapped[str] = mapped_column(Text, default="[]", comment="已完成天数 JSON")
    is_active: Mapped[int] = mapped_column(Integer, default=1, index=True, comment="1=当前激活")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now
    )

    @property
    def completed_days(self) -> list[int]:
        """已完成天数（升序）。"""
        return _load_int_list(self.completed_days_json)

    def set_completed_days(self, days: list[int] | None) -> None:
        """写入已完成天数。"""
        self.completed_days_json = _dump_int_list(sorted({int(d) for d in (days or [])}))

    @property
    def is_finished(self) -> bool:
        """本课程是否已全部完成。"""
        return self.status == STATUS_COMPLETED

    def to_summary(self) -> dict:
        """转成列表/摘要字典（不含课文正文）。"""
        return {
            "curriculum_id": self.id,
            "topic": self.topic,
            "title": self.title,
            "level": self.level,
            "total_days": self.total_days,
            "current_day": self.current_day,
            "status": self.status,
            "is_active": bool(self.is_active),
            "updated_at": self.updated_at.isoformat() if self.updated_at else "",
        }


class CustomCurriculumDayModel(Base):
    """自定义课程的某一天：大纲信息 + 按需生成的课文正文 + 作答留痕。"""

    __tablename__ = "custom_curriculum_days"
    __table_args__ = (
        UniqueConstraint("curriculum_id", "day", name="uq_custom_day_curriculum_day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    curriculum_id: Mapped[int] = mapped_column(Integer, index=True, comment="所属课程 id")
    day: Mapped[int] = mapped_column(Integer, comment="1..total_days")
    title: Mapped[str] = mapped_column(String(200), default="")
    focus: Mapped[str] = mapped_column(String(300), default="")
    gate: Mapped[str] = mapped_column(Text, default="", comment="人话掌握标准")
    objectives_json: Mapped[str] = mapped_column(Text, default="[]")
    quiz_json: Mapped[str] = mapped_column(Text, default="[]", comment="[{q,hint}] 至少 3 题")
    practice_prompt: Mapped[str] = mapped_column(Text, default="")
    lesson_markdown: Mapped[str] = mapped_column(Text, default="", comment="懒生成")
    quiz_answers: Mapped[str] = mapped_column(Text, default="")
    practice_answers: Mapped[str] = mapped_column(Text, default="")

    @property
    def objectives(self) -> list[str]:
        """当天学习目标。"""
        return _load_str_list(self.objectives_json)

    @property
    def quiz(self) -> list[dict]:
        """当天小测题目（``[{q, hint}]``）。"""
        if not self.quiz_json:
            return []
        try:
            data = json.loads(self.quiz_json)
        except (json.JSONDecodeError, TypeError):
            return []
        if not isinstance(data, list):
            return []
        items: list[dict] = []
        for item in data:
            if isinstance(item, dict):
                items.append({"q": str(item.get("q") or ""), "hint": str(item.get("hint") or "")})
        return items
