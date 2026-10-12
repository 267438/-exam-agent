"""
大模型学习相关数据模型
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.models.ai_learning import DEFAULT_COURSE_SLUG


# ==================== 问答 ====================

class AskRequest(BaseModel):
    """检索增强问答请求。"""

    question: str = Field(..., min_length=1, description="学习者的问题")
    top_k: int | None = Field(default=None, ge=1, le=10, description="检索条数，默认取配置")
    include_progress: bool = Field(default=True, description="是否注入学习进度与薄弱点")


class SourceItem(BaseModel):
    """命中的知识卡来源。"""

    chunk_id: int
    day: int
    title: str
    section_type: str
    sub_types: list[str] = Field(default_factory=list)
    score: float
    is_weak: bool = False
    truncated: bool = False
    citation: str = ""


class AskResponse(BaseModel):
    """检索增强问答响应。"""

    answer: str
    sources: list[SourceItem] = Field(default_factory=list)
    knowledge_chars: int = Field(default=0, description="注入的知识块字符数（外发面度量）")
    retrieval_empty: bool = Field(default=False, description="是否未检索到任何笔记内容")


# ==================== 进度与路线 ====================

class DayItem(BaseModel):
    """路线中的一天。"""

    day: int
    practice_available: bool = False
    practice_submitted: bool = False
    stage: str = ""
    topic: str = ""
    difficulty: str = ""
    status: str = Field(description="done / unlocked / locked")
    study_date: str = ""
    quiz_score: float | None = None
    quiz_total: int | None = None
    learned_count: int = 0


class ProgressResponse(BaseModel):
    """进度总览响应。"""

    current_day: int
    max_unlocked_day: int
    total_days: int
    course_slug: str = DEFAULT_COURSE_SLUG
    course_title: str = ""
    allow_generated_days: bool = True
    last_study_date: str = ""
    days_since_last: int | None = None
    learned_count: int = 0
    weak_points: list[str] = Field(default_factory=list)
    progress_notes: list[str] = Field(default_factory=list)
    review_due: int = 0
    review_total: int = 0
    days: list[DayItem] = Field(default_factory=list)


# ==================== 小测 ====================

class QuizQuestion(BaseModel):
    """一道小测题。"""

    chunk_id: int
    index: int
    content: str
    options: list[dict] = Field(default_factory=list)
    has_options: bool = False
    knowledge_point: str = Field(
        default="",
        description="对应当天第 index 个知识点的标题；没有则为空",
    )


class QuizResponse(BaseModel):
    """取题响应。"""

    day: int
    questions: list[QuizQuestion] = Field(default_factory=list)
    answer_exposed: bool = False
    note: str = ""
    all_done: bool = Field(default=False, description="是否已通过全部已生成的课程")
    generation_status: str = Field(
        default="active",
        description=(
            "该天的按需生成状态：active（内容可用）/ generating / pending_review"
            " / failed / rejected / missing"
        ),
    )


class QuizAnswer(BaseModel):
    """单题作答。"""

    question_index: int = Field(..., ge=1, description="题号，从 1 开始")
    answer: str = Field(default="", description="作答内容（选项字母或简答文本）")


class QuizSubmitRequest(BaseModel):
    """提交小测作答。"""

    day: int = Field(..., ge=1, le=25)
    answers: list[QuizAnswer] = Field(default_factory=list)


class QuizGradeItem(BaseModel):
    """单题判分结果。"""

    question_index: int
    judgement: str = Field(description="正确 / 部分正确 / 错误 / 无法判定")
    basis: str = ""
    reason_type: str = ""
    correct_conclusion: str = ""


class QuizSubmitResponse(BaseModel):
    """判分响应。"""

    day: int
    score: float
    total: int
    judged: int = 0
    items: list[QuizGradeItem] = Field(default_factory=list)
    next_action: str = ""
    persisted: int = Field(default=0, description="写入错题本的条数")
    next_day: int | None = Field(
        default=None, description="满分通过后可进入的下一 Day；未通过或内容未生成时为 null"
    )


# ==================== 学习内容 ====================

class LessonSection(BaseModel):
    """学习内容中的一个块（按笔记文档顺序排列）。"""

    chunk_id: int
    section_type: str = Field(description="review / knowledge / exercise / strategy")
    section_label: str = Field(default="", description="中文标签，供前端展示")
    sub_types: list[str] = Field(
        default_factory=list, description="knowledge 块的子锚点：concept / scenario / interview / tool"
    )
    title: str = ""
    content: str = Field(default="", description="Markdown 正文")
    char_count: int = 0


class PriorMiss(BaseModel):
    """上一天仍未掌握的错题摘要。不含答案。"""

    question: str = Field(description="题干，最多 80 字")
    knowledge_point: str = ""


class LessonResponse(BaseModel):
    """某一天的学习内容响应。"""

    day: int
    topic: str = ""
    stage: str = ""
    difficulty: str = ""
    status: str = Field(default="", description="done / unlocked / locked")
    prev_day: int | None = Field(default=None, description="上一个有内容的天")
    next_day: int | None = Field(default=None, description="下一个有内容的天")
    total_chars: int = 0
    knowledge_count: int = 0
    project_contract: dict | None = None
    practice_evidence: dict | None = None
    sections: list[LessonSection] = Field(default_factory=list)
    prior_misses: list[PriorMiss] = Field(
        default_factory=list,
        description="上一天仍未掌握的错题题干。Day 1 或没有时为空数组。只读拼装，不含答案。",
    )
    generation_status: str = Field(
        default="active",
        description=(
            "该天的按需生成状态：active（内容可用）/ generating / pending_review"
            " / failed / rejected / missing。非 active 时 sections 必为空，"
            "由前端渲染生成/审阅面板。"
        ),
    )


# ==================== 间隔复习 ====================

class ReviewItem(BaseModel):
    """一条到期复习项。"""

    chunk_id: int
    review_id: int
    day: int
    title: str
    section_type: str
    is_weak: bool = False
    due_date: str = ""
    overdue_days: int = 0
    interval_days: int = 0
    review_count: int = 0
    course_slug: str = DEFAULT_COURSE_SLUG
    cue: str = ""
    reference: str = ""


class DueReviewResponse(BaseModel):
    """到期复习列表响应。"""

    as_of: str
    count: int
    max_overdue_days: int = 0
    items: list[ReviewItem] = Field(default_factory=list)


class CompleteReviewResponse(BaseModel):
    """完成复习响应。"""

    chunk_id: int
    day: int
    title: str = ""
    next_due_date: str
    interval_days: int
    review_count: int


class CompleteReviewRequest(BaseModel):
    outcome: Literal["remembered", "partial", "forgot"]
    recall: str = Field(min_length=1, max_length=4000, description="揭晓前的回忆作答，自评结果由学习者确认")


class PracticeSubmitRequest(BaseModel):
    command: str = Field(min_length=1, max_length=1000)
    result: str = Field(min_length=20, max_length=4000)
    checked_items: list[int] = Field(min_length=1, description="当日契约验收项，从 1 开始")


# ==================== 入库 ====================

class IngestResponse(BaseModel):
    """手动触发入库的响应（端点已下线，仅 CLI 保留）。"""

    docs_dir: str
    files: int
    chunks_parsed: int
    chunks_upserted: int
    progress_upserted: int
    reviews_created: int = 0
    problems: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0


# ==================== 用户私有资料（CHG-010 / 方案 §7.3）====================

class MaterialCreateRequest(BaseModel):
    """新增私有资料请求。

    ★ 刻意**不包含** `owner_user_id`：所有权由服务端强制赋值，
    避免调用方把资料写进他人空间。
    """

    title: str = Field(..., min_length=1, max_length=300, description="标题")
    content: str = Field(..., min_length=1, description="Markdown 正文")
    day: int = Field(default=1, ge=1, le=25, description="关联的课程天数（用于排序与展示）")
    section_type: str = Field(
        default="knowledge",
        description="块类型：knowledge / review / exercise（仅这些会参与检索）",
    )
    tags: list[str] = Field(default_factory=list, description="检索标签")


class MaterialItem(BaseModel):
    """一条私有资料卡。"""

    chunk_id: int
    day: int
    title: str = ""
    section_type: str = ""
    content: str = ""
    tags: list[str] = Field(default_factory=list)
    char_count: int = 0
    created_at: str = ""


class MaterialListResponse(BaseModel):
    """私有资料列表响应。"""

    count: int = 0
    items: list[MaterialItem] = Field(default_factory=list)


# ==================== 按需生成下一日课程 ====================
#
# 生成物**永远是私有的**（owner_user_id=<uid>），且必须先经人工审核
# 才会物化为可学/可出题的 chunk。详见 services/ai_learning_service 的
# 「按需生成下一日课程」段与 docs 的架构说明。

class GenerationStatusResponse(BaseModel):
    """只读的生成状态响应（前端据此轮询）。"""

    day: int
    status: str = Field(
        default="missing",
        description=(
            "missing（尚未生成）/ generating / pending_review / active"
            " / failed / rejected"
        ),
    )
    error_message: str = Field(default="", description="status=failed 时的失败原因")
    updated_at: str = Field(default="", description="记录最后更新时间（ISO 字符串）")


class GeneratedBlock(BaseModel):
    """生成内容里的普通块（复习衔接 / 动手练习 / 学习策略）。"""

    title: str = ""
    content: str = Field(default="", description="Markdown 正文")


class GeneratedKnowledge(BaseModel):
    """生成内容里的知识点块。"""

    title: str = ""
    content: str = Field(default="", description="Markdown 正文")
    sub_types: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class GeneratedQuizItem(BaseModel):
    """生成内容里的小测题。

    ⚠️ 含 ``answer`` 与 ``explanation``，**仅返回给本人审阅**，
    不会进入题库（题库原文不含答案）。
    """

    question: str = ""
    options: list[dict] = Field(default_factory=list)
    answer: str = Field(default="", description="A/B/C/D 之一")
    explanation: str = ""


class GeneratedDayResponse(BaseModel):
    """某天生成内容的完整审阅视图（含答案与解析，仅本人可见）。

    ⚠️ ``review`` 与 ``ai_review`` 是**两件事**，不可混用：
    - ``review``    —— **复习衔接块数组**（生成内容的一部分，固定为数组）；
    - ``ai_review`` —— **第二家模型**给出的语义质量审查结论（CHG-026，对象）。
    """

    day: int
    status: str = ""
    topic: str = ""
    stage: str = ""
    difficulty: str = ""
    error_message: str = ""
    updated_at: str = ""
    review: list[GeneratedBlock] = Field(default_factory=list)
    knowledge: list[GeneratedKnowledge] = Field(default_factory=list)
    exercise: list[GeneratedBlock] = Field(default_factory=list)
    strategy: list[GeneratedBlock] = Field(default_factory=list)
    quiz: list[GeneratedQuizItem] = Field(default_factory=list)

    # ==================== 生成内容 AI 审查（CHG-026）====================
    # ★ 字段必须显式声明：Pydantic 默认丢弃未声明字段，
    # service 的 _generated_view 里带了 ai_review* 也会在这一层被静默吃掉。
    ai_review: dict = Field(default_factory=dict, description="AI 审查结论（仅建议）")
    ai_reviewed_at: str = Field(default="", description="AI 审查时刻（ISO 字符串）")
    ai_review_model: str = Field(default="", description="执行审查的模型名")
    ai_review_available: bool = Field(
        default=False, description="是否已配置审查模型（读 settings，与行无关）"
    )
    ai_review_model_name: str = Field(
        default="", description="审查模型名（读 settings），供按钮旁明示"
    )


class GenerationActionResponse(BaseModel):
    """生成 / 审核动作的响应（approve / reject / generate 共用）。"""

    day: int
    status: str
    materialized_chunks: int = Field(
        default=0, description="approve 时实际物化（替换）的 chunk 条数"
    )


class PublicCourseItem(BaseModel):
    """既定公开课目录项（只读）。"""

    slug: str
    title: str
    total_days: int
    allow_generated_days: bool
    source: str = ""
