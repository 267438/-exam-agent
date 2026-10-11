"""
大模型学习数据模型：知识卡、学习进度、间隔复习调度

数据来源：docs/ai-learning/*.md（Day 1-4 学习笔记 + 教练日志）
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base

# ★ 公共课程卡的所有者哨兵值（CHG-010 / 方案决策 B）。
#
# 为什么不用 NULL 表示「平台公共」：
# SQLite 的 UNIQUE 约束把 NULL 视为**互不相同**，因此多行
# (NULL, day, anchor) 可以同时存在——唯一约束对公共卡完全失效，
# ingest 的幂等依据会被绕过，公共课程卡重复入库。
#
# 用 NOT NULL 的哨兵值 + 部分唯一索引，语义清晰且约束真正生效。
# 用户名注册规则（见 schemas/auth_schema.USERNAME_PATTERN：不允许以下划线开头）
# 保证真实用户名不会与此哨兵冲突。
PUBLIC_OWNER = "__public__"
# 存量平台课回填值；写入端把 None 收敛为该值或调用方显式传入的 slug（空串禁止入库）。
DEFAULT_COURSE_SLUG = "agent-learning"


class AiLearningChunk(Base):
    """大模型学习知识卡（检索最小单元）。

    一个 chunk 对应笔记里的一个三级标题块，例如「### 知识点 1：Embedding」。
    小测题目只入库不参与问答检索（section_type="question"）。

    所有权（CHG-010）：
    - ``owner_user_id == PUBLIC_OWNER``：平台公共课程卡，全站共享、只读，由 CLI ingest 写入。
    - ``owner_user_id == <用户名>``：该用户的私有资料卡，仅本人可检索。

    唯一约束由 ORM / Alembic 中的两条部分唯一索引实现。
    SQLite 与 PostgreSQL 使用相同 WHERE 条件；公共哨兵不关联 users。
    """

    __tablename__ = "ai_learning_chunk"
    __table_args__ = (
        Index("uq_chunk_public_slug_day_anchor", "course_slug", "day", "anchor", unique=True,
              sqlite_where=text("owner_user_id = '__public__'"),
              postgresql_where=text("owner_user_id = '__public__'")),
        Index("uq_chunk_owner_slug_day_anchor", "owner_user_id", "course_slug", "day", "anchor", unique=True,
              sqlite_where=text("owner_user_id <> '__public__'"),
              postgresql_where=text("owner_user_id <> '__public__'")),
    )

    # 主键
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # ★ 所有者：PUBLIC_OWNER 或用户名（NOT NULL，见模块级 PUBLIC_OWNER 注释）
    owner_user_id: Mapped[str] = mapped_column(
        String(50), nullable=False, default=PUBLIC_OWNER, index=True,
        comment="所有者：__public__ 为平台课程，其它为用户名",
    )

    # 来源：course（ingest 生成）/ user（用户自建）
    origin: Mapped[str] = mapped_column(
        String(20), nullable=False, default="course", comment="来源：course / user"
    )

    # 课身份（CHG-046）：第二门课不能与第一门撞 (day, anchor)
    course_slug: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default=DEFAULT_COURSE_SLUG,
        index=True,
        comment="公开课 slug，默认 agent-learning",
    )

    # 课程天数 1..N（agent-learning 含生成可到 25）
    day: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="课程天数")

    # 块类型：knowledge / review / question / exercise / strategy / route
    section_type: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True, comment="块类型"
    )

    # 子类型锚点列表：concept / scenario / interview / terms / tool
    # 一个知识点块同时含「概念解释 / 应用场景 / 常见面试题」，故为列表
    sub_types: Mapped[list] = mapped_column(JSON, default=list, comment="子类型锚点列表")

    # 同日内的顺序号
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="同日内的顺序号")

    # 标题，如「知识点 1：Embedding — 文本的『语义指纹』」
    title: Mapped[str] = mapped_column(String(300), default="", comment="标题")

    # Markdown 正文
    content: Mapped[str] = mapped_column(Text, default="", comment="Markdown 正文")

    # 选择题选项 [{"key": "A", "text": "..."}]
    options: Mapped[list] = mapped_column(JSON, default=list, comment="选择题选项")

    # 抽取出的 java 代码块（便于单独展示与调试）
    java_code: Mapped[str] = mapped_column(Text, default="", comment="抽取出的 java 代码块")

    # 检索标签
    tags: Mapped[list] = mapped_column(JSON, default=list, comment="检索标签")

    # 是否为薄弱点（来源：进度记录的「薄弱点记录」）
    is_weak: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否属于学习者薄弱点"
    )

    # 来源文件名
    source_file: Mapped[str] = mapped_column(String(120), default="", comment="来源文件名")

    # 稳定锚点，用于幂等 upsert，如 "day04:knowledge:2"
    anchor: Mapped[str] = mapped_column(String(200), default="", comment="稳定锚点")

    # 预留：向量检索时填充
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True, comment="预留：向量")

    # 正文字符数，用于上下文预算
    char_count: Mapped[int] = mapped_column(Integer, default=0, comment="正文字符数")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class AiLearningProgress(Base):
    """每日学习进度。

    来源：笔记的「【学习进度记录】」代码块，以及教练日志（2026-08-31.md）。
    小测成绩只存在于教练日志中，笔记正文不含答案。
    """

    __tablename__ = "ai_learning_progress"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "course_slug", "day",
            name="uq_ai_learning_progress_user_slug_day",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 用户标识（第一阶段默认 default）
    user_id: Mapped[str] = mapped_column(String(50), default="default", index=True)

    course_slug: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default=DEFAULT_COURSE_SLUG,
        index=True,
        comment="公开课 slug",
    )

    # 课程天数
    day: Mapped[int] = mapped_column(Integer, nullable=False, comment="课程天数")

    # 学习日期 YYYY-MM-DD
    study_date: Mapped[str] = mapped_column(String(10), default="", comment="学习日期")

    # 学习主题
    topic: Mapped[str] = mapped_column(String(400), default="", comment="学习主题")

    # 掌握状态
    mastery_status: Mapped[str] = mapped_column(String(50), default="待评估", comment="掌握状态")

    # 间隔说明，如「距上次学习隔了24天」
    interval_note: Mapped[str] = mapped_column(Text, default="", comment="间隔说明")

    # 已学知识点列表
    learned_points: Mapped[list] = mapped_column(JSON, default=list, comment="已学知识点")

    # 待学路线列表
    pending_route: Mapped[list] = mapped_column(JSON, default=list, comment="待学路线")

    # 薄弱点列表
    weak_points: Mapped[list] = mapped_column(JSON, default=list, comment="薄弱点列表")

    # 小测得分，如 2.5
    quiz_score: Mapped[float | None] = mapped_column(Float, nullable=True, comment="小测得分")

    # 小测题数，如 3
    quiz_total: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="小测题数")

    # 是否已作答
    quiz_taken: Mapped[bool] = mapped_column(Boolean, default=False, comment="小测是否已作答")

    # 学习者提交的命令、结果与验收项；仅为自评，不意味着服务器执行过代码。
    practice_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="实战自评证据")

    # 来源文件名
    source_file: Mapped[str] = mapped_column(String(120), default="", comment="来源文件名")

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class AiLearningReview(Base):
    """间隔复习调度（SM-2 简化版）。

    基础间隔序列 [1, 2, 4, 7, 15, 30]；薄弱点知识卡间隔上限压到 7 天并置顶。
    """

    __tablename__ = "ai_learning_review"
    __table_args__ = (
        UniqueConstraint("user_id", "chunk_id", name="uq_ai_learning_review_user_chunk"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    user_id: Mapped[str] = mapped_column(String(50), default="default", index=True)

    # ★ 该用户是否在此卡上薄弱（CHG-010 / 方案 L2）。
    #
    # 这是「用户薄弱点」的**权威来源**。chunk 上的 is_weak 另有语义：
    # 它标记的是课程自带的「复习块」（教练预设的高遗忘风险点），属课程结构属性，
    # 与具体用户无关。两者不可混淆——详见 services/retriever.py 的 is_weak 合并逻辑。
    is_weak: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="该用户是否在此卡上薄弱"
    )

    # 关联知识卡
    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("ai_learning_chunk.id"), nullable=False, index=True, comment="知识卡 ID"
    )

    # 到期日期 YYYY-MM-DD
    due_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True, comment="到期日期")

    # 当前间隔天数
    interval_days: Mapped[int] = mapped_column(Integer, default=1, comment="间隔天数")

    # 已复习次数
    review_count: Mapped[int] = mapped_column(Integer, default=0, comment="已复习次数")

    # 上次复习日期
    last_reviewed_at: Mapped[str | None] = mapped_column(
        String(10), nullable=True, comment="上次复习日期"
    )

    # 状态：pending / done / suspended
    status: Mapped[str] = mapped_column(String(20), default="pending", comment="状态")

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class AiLearningCourse(Base):
    """既定公开课目录（ingest 写入，API 只读）。"""

    __tablename__ = "ai_learning_course"

    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    total_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    allow_generated_days: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="最近一次 ingest"
    )


class AiLearningSeed(Base):
    """按课播种标记。幂等判据是本表而不是 users.seeded_at（CHG-046）。"""

    __tablename__ = "ai_learning_seed"
    __table_args__ = (
        UniqueConstraint("user_id", "course_slug", name="uq_ai_learning_seed_user_slug"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    course_slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    seeded_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="该课播种时刻"
    )
