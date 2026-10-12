"""考公专项事件账本；普通课程的门控与复习不使用这些表。"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class ExamPlan(Base):
    __tablename__ = "exam_plan"
    __table_args__ = (
        UniqueConstraint("user_id", "confirm_key", name="uq_exam_plan_confirmation"),
        Index("uq_exam_active_plan", "user_id", unique=True,
              sqlite_where=text("status = 'active'"),
              postgresql_where=text("status = 'active'")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    confirm_key: Mapped[str] = mapped_column(String(100), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="active")
    target_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    weekly_minutes: Mapped[list] = mapped_column(JSON, default=list)
    scope: Mapped[str] = mapped_column(String(80), default="henan-data-foundations")
    content_version: Mapped[str] = mapped_column(String(80))
    rules_version: Mapped[str] = mapped_column(String(20), default="1")
    week_start: Mapped[str] = mapped_column(String(10))
    week_end: Mapped[str] = mapped_column(String(10))
    week_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    change_history: Mapped[list] = mapped_column(JSON, default=list)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime)


class ExamTask(Base):
    __tablename__ = "exam_task"
    __table_args__ = (UniqueConstraint("user_id", "task_key", name="uq_exam_task_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    plan_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    task_key: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    skill_id: Mapped[str] = mapped_column(String(50))
    scheduled_date: Mapped[str] = mapped_column(String(10), index=True)
    original_due_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    estimated_minutes: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    # 发布时的完整私有快照；API 显式投影，未提交绝不返回 answer/analysis。
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    result_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ExamAttempt(Base):
    __tablename__ = "exam_attempt"
    __table_args__ = (
        UniqueConstraint("user_id", "submission_id", "question_id", "question_version",
                         name="uq_exam_attempt_submission"),
        UniqueConstraint("user_id", "task_id", "question_id", name="uq_exam_task_first_answer"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    task_id: Mapped[int] = mapped_column(Integer, index=True)
    submission_id: Mapped[str] = mapped_column(String(100))
    question_id: Mapped[str] = mapped_column(String(80))
    question_version: Mapped[str] = mapped_column(String(20))
    family_id: Mapped[str] = mapped_column(String(80))
    skill_id: Mapped[str] = mapped_column(String(50), index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    answer: Mapped[str | None] = mapped_column(String(5), nullable=True)
    reasoning: Mapped[str] = mapped_column(String(2000), default="")
    confidence: Mapped[str | None] = mapped_column(String(20), nullable=True)
    hint_level: Mapped[int] = mapped_column(Integer, default=0)
    repeat: Mapped[bool] = mapped_column(default=False)
    elapsed_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timing_valid: Mapped[bool] = mapped_column(default=False)
    correct: Mapped[bool | None] = mapped_column(nullable=True)
    evaluation_status: Mapped[str] = mapped_column(String(20))
    error_reason: Mapped[str] = mapped_column(String(50), default="待确认")
    error_reason_source: Mapped[str] = mapped_column(String(20), default="unconfirmed")
    submitted_at: Mapped[datetime] = mapped_column(DateTime)
    wrong_question_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
