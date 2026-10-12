"""
LLM 用量流水（CHG-033）。

独立表而不是只在 users 上累加：管理员能按次对账，失败/无 usage 的调用不会
把脏数据写进月计数。users.token_used_month 是门控快照，本表是明细。
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class LlmUsageEvent(Base):
    """一次 LLM 调用的 token 用量。"""

    __tablename__ = "llm_usage_event"
    __table_args__ = (UniqueConstraint("call_id", name="uq_llm_usage_event_call_id"),)

    call_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="用户名")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True, comment="记账时间"
    )
    model: Mapped[str] = mapped_column(String(100), default="", comment="上游模型名")
    purpose: Mapped[str] = mapped_column(
        String(32), default="", comment="chat/ask/generate/revise/review/grade/plan/pregen/lesson/analyze"
    )
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
