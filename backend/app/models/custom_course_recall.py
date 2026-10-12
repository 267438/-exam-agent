"""
自建课答对题的召回行（CHG-049）。

答对的小测题不进错题本。本表只存题干和正确答案的快照，
到期后由今日待办以 ``recall_due`` 带回。

★ SQLite 默认不开 ``PRAGMA foreign_keys``，删除课程时由
``CustomCourseRepository.delete_course`` 显式删行，不依赖级联。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base

RECALL_STATUS_PENDING = "pending"
RECALL_STATUS_DONE = "done"


class CustomCourseRecall(Base):
    """某用户某课某题的召回调度。``(user_id, course_id, day, question_index)`` 唯一。"""

    __tablename__ = "custom_course_recall"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "course_id",
            "day",
            "question_index",
            name="uq_custom_course_recall_question",
        ),
        Index("ix_custom_course_recall_due", "user_id", "status", "due_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("custom_course.id"), nullable=False, index=True
    )
    day: Mapped[int] = mapped_column(Integer, nullable=False)
    # 与小测题号一致，从 1 起
    question_index: Mapped[int] = mapped_column(Integer, nullable=False)

    question: Mapped[str] = mapped_column(Text, nullable=False, default="")
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # YYYY-MM-DD，与错题 next_review_date、公开课 due_date 同一口径
    due_date: Mapped[str] = mapped_column(String(10), nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    # pending / done
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=RECALL_STATUS_PENDING
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
