"""
大模型学习「按需生成的一天课程」数据模型。

**为什么要单独建表,而不是复用 ``ai_learning_chunk``**：

``ai_learning_chunk`` 存放的是**已生效**的内容（平台公共课程卡 + 用户私有资料卡），
取课、取题、门控推进、检索全都直接读它。若把「待审」内容也写进该表，
就必须在每一个查询点都记得加「状态 = 已生效」的过滤——漏掉任何一处即泄漏,
属于 fail-open 设计。

本表独立存放**尚未生效**的生成结果,使「待审不可学」成为结构性保证:
待审内容根本不在 chunk 表里,所以取课/取题天然读不到它。

生效路径:审核通过（approve）时才把本表内容**物化**为该用户的私有 chunk
（``owner_user_id=<uid>``、``origin='user'``、``anchor='gen:<uid>:<day>:<section>:<seq>'``）。
本表自身不参与检索与门控,只记录生成态与审核轨迹。
"""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base
from app.models.ai_learning import DEFAULT_COURSE_SLUG

# ==================== 生成与审核状态 ====================
#
# 取值定义在模型层而非 services,理由与 PUBLIC_OWNER 相同（见 models/ai_learning.py）:
# repository 需要这些状态,而 repository **只依赖 models**——
# 若把它们放在 services,就会出现 repositories → services 的反向依赖。

#: 正在生成:已落库占位,尚未（或正在）调用 LLM。
#: 先落库再调 LLM 是并发保护的关键,见 service 的 generate_day_content。
STATUS_GENERATING = "generating"

#: 生成完成,等待人工审核。
#: ★ 此状态下内容**不可学、不可出题**——它还没被物化成 chunk。
STATUS_PENDING_REVIEW = "pending_review"

#: 审核通过并已物化为该用户的私有 chunk,可学、可出题、可检索。
STATUS_ACTIVE = "active"

#: 生成失败（LLM 调用或校验失败）。下次请求会自动重试。
STATUS_FAILED = "failed"

#: 人工弃用。**不自动重生**,除非用户显式点「重新生成」。
STATUS_REJECTED = "rejected"

#: 表内无记录时对外呈现的状态（非持久化状态,只用于 API 响应）
STATUS_MISSING = "missing"

#: 持久化的全部状态
PERSISTED_STATUSES = (
    STATUS_GENERATING,
    STATUS_PENDING_REVIEW,
    STATUS_ACTIVE,
    STATUS_FAILED,
    STATUS_REJECTED,
)

#: 对外暴露的全部状态（含 STATUS_MISSING）
ALL_STATUSES = (STATUS_MISSING,) + PERSISTED_STATUSES

# ==================== 物化锚点 ====================
#
# 生成物审核通过后会被物化为 ai_learning_chunk 里的**用户私有卡**。
# 其 anchor 必须与用户自建资料的 'user:' 前缀**刻意区分**,
# 这样晋升 CLI（scripts/promote_day_content.py）只筛 'gen:' 开头的行,
# 就绝不会误伤用户自建资料卡。
#
# ⚠️ 前缀值一经发布不可更改:已入库行的 anchor 依赖它做幂等与筛选。

#: 生成物 chunk 的 anchor 前缀
ANCHOR_PREFIX = "gen:"


def generated_anchor(user_id: str, day: int, section_type: str, seq: int) -> str:
    """构造生成物私有 chunk 的稳定锚点。

    形如 ``gen:<uid>:<day>:<section>:<seq>``,与用户自建资料的
    ``user:<uid>:<day>:<section>:<seq>`` 互不冲突。

    Args:
        user_id: 归属用户。
        day: 课程天数。
        section_type: 块类型（knowledge / review / exercise / strategy / question）。
        seq: 同日同类型内的顺序号。

    Returns:
        稳定锚点字符串。
    """
    return f"{ANCHOR_PREFIX}{user_id}:{day}:{section_type}:{seq}"


def generated_anchor_like(user_id: str, day: int) -> str:
    """构造用于 ``LIKE`` 筛选「某用户某天全部生成物」的锚点模式。

    供清除/重置生成物时使用（如 ``delete_generated_chunks``）。

    Args:
        user_id: 归属用户。
        day: 课程天数。

    Returns:
        形如 ``gen:<uid>:<day>:%`` 的 LIKE 模式。
    """
    return f"{ANCHOR_PREFIX}{user_id}:{day}:%"


class AiLearningGeneratedDay(Base):
    """某用户某课某天的「按需生成」课程内容与审核状态。``(user_id, course_slug, day)`` 唯一。

    状态流转（取值见 services/ai_learning_generation_constants.py）：
    ``generating`` → ``pending_review`` → ``active``；旁路 ``failed``（可自动重试）
    与 ``rejected``（人工弃用,不自动重生）。``generating`` 超过 120 秒视为崩溃残留,
    可被下一次请求接管重试。
    """

    __tablename__ = "ai_learning_generated_day"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "course_slug", "day",
            name="uq_ai_learning_generated_day_user_slug_day",
        ),
    )

    # 主键
    generation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    execution_token: Mapped[str | None] = mapped_column(String(36), nullable=True)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # ★ 归属用户（NOT NULL）。生成物**永远是私有的**：
    # API 侧只能写本字段等于已认证会话的用户；要让内容变成公共课程卡,
    # 只能走 CLI 晋升脚本,这样「平台课程只读共享资产」的约束不被破坏。
    user_id: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True, comment="归属用户"
    )

    course_slug: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default=DEFAULT_COURSE_SLUG,
        index=True,
        comment="公开课 slug",
    )

    # 课程天数 1..N（agent-learning 含生成可到 25）
    day: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True, comment="课程天数"
    )

    # 生成与审核状态：generating / pending_review / active / failed / rejected
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="generating", comment="生成与审核状态"
    )

    # 该天的主题元信息（取自 25 天路线表,供审核界面展示与防串天校验）
    topic: Mapped[str] = mapped_column(
        String(400), nullable=False, default="", comment="学习主题"
    )
    stage: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="所属阶段"
    )
    difficulty: Mapped[str] = mapped_column(
        String(20), nullable=False, default="", comment="难度"
    )

    # 结构化正文：{"review": [...], "knowledge": [...], "exercise": [...], "strategy": [...]}
    # 用结构化 JSON 而非 Markdown 的原因见 services/ai_learning_generation_validate.py：
    # 现有解析器对格式不符是「静默跳过」,会让 LLM 产出变成无信号的空内容。
    content_json: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict, comment="结构化正文"
    )

    # 小测题目,**含 answer / explanation**,仅服务端与审核界面使用;
    # 物化时 answer/explanation 不写入前端可见的 chunk 内容。
    quiz: Mapped[list] = mapped_column(
        JSON, nullable=False, default=list, comment="小测（含答案与解析）"
    )

    # LLM 原始输出,便于排查生成问题,以及晋升为公共卡后追溯来源
    raw_llm_output: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="LLM 原始输出"
    )

    # 失败原因（status=failed 时非空,供前端提示与排查）
    error_message: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="失败原因"
    )

    # 进入 generating 的时刻。崩溃后据此判断是否超时、可否接管重试。
    generating_started_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="开始生成的时刻"
    )

    # 审核动作（approve / reject）发生的时刻
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="审核时刻"
    )

    # ==================== AI 审查结论（CHG-026） ====================
    # ⚠️ 与上面的 ``reviewed_at`` 是**两件事**：
    #   - ``reviewed_at`` / ``status``  = **人工**审核（approve / reject）的轨迹；
    #   - ``ai_review*``                = **第二家模型**的语义质量审查结论（仅建议，不门控）。
    # ``restart_generated`` 只清 ``ai_*``，**禁止**动 ``reviewed_at``。
    ai_review: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict, comment="AI 审查结论（仅建议）"
    )
    ai_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="AI 审查时刻"
    )
    ai_review_model: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="执行审查的模型名"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
