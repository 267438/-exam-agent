"""
大模型学习相关数据模型
"""

from pydantic import BaseModel, Field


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


class QuizResponse(BaseModel):
    """取题响应。"""

    day: int
    questions: list[QuizQuestion] = Field(default_factory=list)
    answer_exposed: bool = False
    note: str = ""
    all_done: bool = Field(default=False, description="是否已通过全部已生成的课程")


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
    sections: list[LessonSection] = Field(default_factory=list)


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
