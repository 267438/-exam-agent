"""
用户画像数据模型：定义用户备考画像表的 SQLAlchemy ORM 模型
"""

from datetime import datetime

from sqlalchemy import String, Text, DateTime, Integer, JSON, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class UserProfile(Base):
    """用户备考画像表。"""
    __tablename__ = "user_profiles"

    # 主键
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 用户标识（第一阶段默认 default）
    user_id: Mapped[str] = mapped_column(String(50), default="default", unique=True, index=True, comment="用户标识")

    # 目标考试，例如国考、省考、事业单位等
    target_exam: Mapped[str] = mapped_column(String(50), default="", comment="目标考试类型")

    # 目标地区或岗位方向
    target_region: Mapped[str] = mapped_column(String(100), default="", comment="目标地区/岗位方向")

    # 考试日期；未知则为 null
    exam_date: Mapped[str | None] = mapped_column(String(10), nullable=True, comment="考试日期 YYYY-MM-DD")

    # 距离考试天数；未知则为 null
    days_to_exam: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="距考试天数")

    # 每日可学习分钟数；未知则为 null
    daily_available_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="每日可学习分钟数")

    # 备考阶段枚举：基础学习、专项强化、套题冲刺、考前回顾、未知
    current_stage: Mapped[str] = mapped_column(String(20), default="未知", comment="当前备考阶段")

    # 优势模块列表
    strengths: Mapped[list] = mapped_column(JSON, default=list, comment="优势模块列表")

    # 薄弱模块列表
    weaknesses: Mapped[list] = mapped_column(JSON, default=list, comment="薄弱模块列表")

    # 高频错因列表
    high_frequency_error_reasons: Mapped[list] = mapped_column(JSON, default=list, comment="高频错因列表")

    # 用户常见学习节奏
    study_rhythm: Mapped[str] = mapped_column(String(200), default="未知", comment="学习节奏描述")

    # 风险提醒列表
    risk_flags: Mapped[list] = mapped_column(JSON, default=list, comment="风险提醒列表")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")
