"""SQLAlchemy 模型：用户档案 / 学习计划 / 错题记录。

第一期刻意**不上关联表**：薄弱模块用 JSON 数组文本存在 ``user_profiles.weak_modules_json`` 里。
个人备考场景，薄弱模块是个位数量级，先保证「可演示」而不是「可扩展」。

三张表一次建齐，避免后续反复迁移。
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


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
