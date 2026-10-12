"""
学习计划数据模型：定义学习计划表的 SQLAlchemy ORM 模型
"""

from datetime import datetime

from sqlalchemy import String, Text, DateTime, Integer, JSON, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class StudyPlan(Base):
    """学习计划表。"""
    __tablename__ = "study_plans"

    # 主键
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 用户标识（第一阶段默认 default）
    user_id: Mapped[str] = mapped_column(String(50), default="default", index=True, comment="用户标识")

    # 计划目标描述
    plan_goal: Mapped[str] = mapped_column(Text, default="", comment="计划目标")

    # 今日任务 JSON（date + total_minutes + tasks[]）
    today: Mapped[dict] = mapped_column(JSON, default=dict, comment="今日任务")

    # 7 天计划 JSON（数组，每项包含 day/date/focus/tasks[]）
    seven_day_plan: Mapped[list] = mapped_column(JSON, default=list, comment="7 天计划")

    # 模块分配 JSON（数组，每项包含 module/weekly_minutes/reason）
    module_allocation: Mapped[list] = mapped_column(JSON, default=list, comment="模块时间分配")

    # 检查点 JSON（数组）
    checkpoints: Mapped[list] = mapped_column(JSON, default=list, comment="阶段检查点")

    # 假设说明（当信息不足时的默认假设）
    assumptions: Mapped[list] = mapped_column(JSON, default=list, comment="假设说明列表")

    # 每日执行指引 JSON（start_now_task / minimum_viable_task / if_delayed_adjustment）
    daily_execution: Mapped[dict] = mapped_column(JSON, default=dict, comment="每日执行指引")

    # 追问问题（信息不足时向用户追问）
    follow_up_question: Mapped[str] = mapped_column(Text, default="", comment="追问问题")

    # 生成该计划时的原始 LLM 完整 JSON 输出（便于追溯）
    raw_llm_output: Mapped[str] = mapped_column(Text, default="", comment="原始 LLM JSON 输出")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), comment="创建时间")
