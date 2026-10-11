"""
自定义课程数据模型（规格 §4）。

五张表：课程 / 资料 / 检索单元 / 讲义 / 进度。
与 ``ai_learning_*`` **完全分表**，避免污染平台课程索引。

★ 隔离约束（CHG-010）：
- 五张表的 ``user_id`` 一律 ``nullable=False`` 且**不设默认值**，
  让遗漏在写入点即报错，而不是静默落到某个公共属主。
- 属主查询必须带 ``user_id`` 条件，按主键直取即水平越权。

★ SQLite 默认不开 ``PRAGMA foreign_keys``，``ForeignKey`` 仅作文档语义；
实际级联删除由 ``CustomCourseRepository.delete_course`` 显式按表执行。
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class CustomCourse(Base):
    """自定义课程主表。"""

    __tablename__ = "custom_course"
    __table_args__ = (
        # 常用列表查询：某用户的课程按状态 / 创建时间筛选
        Index("ix_custom_course_user_status", "user_id", "status"),
        Index("ix_custom_course_user_created", "user_id", "created_at"),
    )

    generation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    execution_token: Mapped[str | None] = mapped_column(String(36), nullable=True)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 属主（用户名），必填无默认
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    # 用户原始需求，如「Java 基础」
    topic: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # LLM 生成的课程名，预览时展示
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    # beginner / intermediate / advanced
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="beginner")

    # 用户提示的天数；未填由模型决定
    target_days: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 用户提示的每日分钟数；未填则假设 45
    daily_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # 用户填写的课程描述（选填；空串表示未提供，会注入大纲/讲义 prompt）
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # 用户自我身份 / 背景（选填；空串表示未提供，会注入大纲/讲义 prompt）
    # ⚠️ 命名刻意避开 `identity`：本仓库「身份」专指鉴权身份（CHG-010 / AGENTS 规则 7）。
    learner_identity: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # llm（无资料）/ materials（创建时带了资料）
    source_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="llm")

    # generating / failed / draft / active / completed
    # generating：大纲 LLM 后台跑；failed：首次大纲失败（可重新生成）
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", index=True
    )

    # 锁定后的大纲（见规格 §5.1），草稿可被重生成覆盖
    outline: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    # 模型声明的假设
    assumptions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # 信息不足时的一句追问，不阻塞确认
    follow_up_question: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # 大纲原始 JSON，便于追溯
    raw_outline_llm: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # 大纲生成失败原因（status=failed 时给前端看）；成功后清空
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # 大纲 generating 崩溃后超时回收依据（与讲义行同构）
    generating_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # ==================== AI 审查结论（CHG-026） ====================
    # 列名一律带 `ai_` 前缀：本表已有「人工审核」语义的字段（如 confirmed_at），
    # 且仓库里 `review` 已被错题复盘 / 间隔复习占用，裸 `review` 会撞名。
    #
    # ⚠️ ``default=dict`` 是 Python 侧默认值，``sync_schema`` 补出的列**实际可空**，
    # 老行为 NULL；所有读取点必须写 ``row.outline_ai_review or {}``。

    # 最近一次 AI 审查结论（结构见 services/generation_review_validation.normalize_review）
    outline_ai_review: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    # 审查时刻；None 表示从未审查
    outline_ai_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # 执行审查的模型名（展示用，便于区分换了审查厂商）
    outline_ai_review_model: Mapped[str] = mapped_column(String(100), nullable=False, default="")

    # 确认开课时间
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class CustomCourseMaterial(Base):
    """创建时提交的资料原文；确认后冻结。"""

    __tablename__ = "custom_course_material"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    course_id: Mapped[int] = mapped_column(
        ForeignKey("custom_course.id"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )


class CustomCourseChunk(Base):
    """本课检索单元（与 ``ai_learning_chunk`` 分表）。"""

    __tablename__ = "custom_course_chunk"
    __table_args__ = (
        UniqueConstraint("course_id", "anchor", name="uq_custom_course_chunk_anchor"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    course_id: Mapped[int] = mapped_column(
        ForeignKey("custom_course.id"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    # material / lesson
    origin: Mapped[str] = mapped_column(String(20), nullable=False, default="material")

    # 资料为 NULL；讲义为对应 Day
    day: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # knowledge / exercise / question / material
    section_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # 稳定键，见规格 §4.3
    anchor: Mapped[str] = mapped_column(String(200), nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )


class CustomCourseLesson(Base):
    """按天生成的讲义 + 小测。``(course_id, day)`` 唯一。"""

    __tablename__ = "custom_course_lesson"
    __table_args__ = (
        UniqueConstraint("course_id", "day", name="uq_custom_course_lesson_day"),
    )

    generation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    execution_token: Mapped[str | None] = mapped_column(String(36), nullable=True)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    course_id: Mapped[int] = mapped_column(
        ForeignKey("custom_course.id"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    day: Mapped[int] = mapped_column(Integer, nullable=False)

    # generating / ready / failed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="generating")

    # 给前端阅读的正文，**不含答案**
    lesson_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    knowledge_points: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # 含 answer / explanation，仅服务端使用
    quiz: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # 与 quiz 按题号对齐的备用题。旧行没有则为空列表；未通过时只替换做错的位置。
    quiz_spares: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    raw_llm_output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # ==================== AI 审查结论（CHG-026） ====================
    # 讲义表刻意不用裸 `review`：与错题 `/api/review`、间隔复习 `/ai-learning/review/*` 撞名。
    # ⚠️ 内容一被重写（进入 generating / 写成 ready）必须清空这三列，
    # 否则「上一版的审查意见配新讲义」比没有审查更误导（见 service 的清空规则）。
    ai_review: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    ai_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ai_review_model: Mapped[str] = mapped_column(String(100), nullable=False, default="")

    # 崩溃后超时回收依据
    generating_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class CustomCourseProgress(Base):
    """某课程某天的学习进度。``(user_id, course_id, day)`` 唯一。"""

    __tablename__ = "custom_course_progress"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "course_id", "day", name="uq_custom_course_progress_day"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    course_id: Mapped[int] = mapped_column(
        ForeignKey("custom_course.id"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    day: Mapped[int] = mapped_column(Integer, nullable=False)

    quiz_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quiz_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quiz_taken: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # quiz_score >= 2（PASS_SCORE）
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # 最近一次提交，便于复盘
    answers: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # 首次成功返回讲义的时间
    studied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
