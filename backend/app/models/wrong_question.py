"""
错题数据模型：定义错题表的 SQLAlchemy ORM 模型
"""

from datetime import datetime

from sqlalchemy import String, Text, DateTime, Integer, JSON, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class WrongQuestion(Base):
    """错题记录表。"""
    __tablename__ = "wrong_questions"

    # 主键
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 题目内容
    question: Mapped[str] = mapped_column(Text, nullable=False, comment="题目内容")

    # 用户答案
    user_answer: Mapped[str] = mapped_column(Text, default="", comment="用户答案")

    # 正确答案
    correct_answer: Mapped[str] = mapped_column(Text, default="", comment="正确答案")

    # 所属模块（行测/申论/通用等）
    module: Mapped[str] = mapped_column(String(50), default="通用", comment="所属模块")

    # 错误原因分类
    error_reason: Mapped[str] = mapped_column(
        String(50), default="", comment="错误原因：知识点不熟/审题失误/计算错误/方法不当/时间分配不合理/选项辨析不清"
    )

    # AI 分析结果
    analysis: Mapped[str] = mapped_column(Text, default="", comment="AI 分析结果")

    # 下次避免方法
    avoidance_tip: Mapped[str] = mapped_column(Text, default="", comment="下次避免方法")

    # 正确解题方法
    correct_method: Mapped[str] = mapped_column(Text, default="", comment="正确解题方法")

    # 知识点
    knowledge_point: Mapped[str] = mapped_column(String(200), default="", comment="知识点")

    # 次要错因列表
    secondary_error_reasons: Mapped[list] = mapped_column(JSON, default=list, comment="次要错因列表")

    # 同类训练建议 JSON
    similar_training: Mapped[dict] = mapped_column(JSON, default=dict, comment="同类训练建议")

    # 下次复习日期
    next_review_date: Mapped[str | None] = mapped_column(String(10), nullable=True, comment="下次复习日期 YYYY-MM-DD")

    # 掌握状态：0=未掌握, 1=已复习, 2=已掌握
    mastery_level: Mapped[int] = mapped_column(Integer, default=0, comment="掌握状态：0=未掌握,1=已复习,2=已掌握")

    # 用户标识（第一阶段默认 default）
    user_id: Mapped[str] = mapped_column(String(50), default="default", comment="用户标识")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), comment="创建时间")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")
