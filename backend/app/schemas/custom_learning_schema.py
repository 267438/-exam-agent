"""自定义学习计划 Schema：生成课程、当前课、交小测 / 练习、翻页、课程列表。

进度响应刻意**对齐** ``learning_schema.LearningProgressResponse``（前端/Streamlit 好复用），
只有三处差异：

1. 多出课程身份字段 ``curriculum_id`` / ``topic`` / ``title`` / ``total_days`` / ``level``；
2. 用 ``practice_submitted`` 替代 ``repo_check_passed``（自定义课不跑仓库命令）；
3. 课文 ``lesson`` 直接复用 ``LessonPayload``，不复制第二份定义。
"""

from pydantic import BaseModel, Field, field_validator

from app.schemas.learning_schema import LessonPayload

# 允许的课程难度
LEVELS: tuple[str, ...] = ("零基础", "入门", "进阶")

MIN_TOTAL_DAYS = 3
MAX_TOTAL_DAYS = 14
DEFAULT_TOTAL_DAYS = 7


class CustomGenerateRequest(BaseModel):
    """生成一份按天课程。``topic`` 是唯一必填项。"""

    topic: str = Field(..., description="科目/主题，如 Java")
    total_days: int = Field(default=DEFAULT_TOTAL_DAYS, ge=MIN_TOTAL_DAYS, le=MAX_TOTAL_DAYS)
    level: str = Field(default="零基础", description="零基础 | 入门 | 进阶")
    daily_hours: float = Field(default=0, ge=0, le=24, description="每日建议学习时长")
    user_request: str = Field(default="", description="补充说明（可选）")
    user_id: str = Field(default="default", description="用户标识")

    @field_validator("topic")
    @classmethod
    def _clean_topic(cls, value: str) -> str:
        """去掉首尾空白并限制长度；空值直接报错（API 层转 400）。"""
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("科目不能为空")
        if len(cleaned) > 80:
            raise ValueError("科目最长 80 个字符")
        return cleaned

    @field_validator("level")
    @classmethod
    def _check_level(cls, value: str) -> str:
        """只接受登记在案的难度值。"""
        cleaned = (value or "").strip() or "零基础"
        if cleaned not in LEVELS:
            raise ValueError(f"难度只能是：{'、'.join(LEVELS)}")
        return cleaned


class CustomProgressResponse(BaseModel):
    """当前自定义课程进度 + 当天课文。"""

    curriculum_id: int
    topic: str
    title: str
    level: str
    total_days: int
    current_day: int
    status: str
    quiz_submitted: bool
    practice_submitted: bool
    completed_days: list[int] = Field(default_factory=list)
    lesson: LessonPayload | None = None
    advanced: bool = False
    created_next: bool = False


class CustomCurriculumSummary(BaseModel):
    """课程列表项（不含课文正文）。"""

    curriculum_id: int
    topic: str
    title: str
    level: str
    total_days: int
    current_day: int
    status: str
    is_active: bool
    updated_at: str = ""


class CustomCurriculumListResponse(BaseModel):
    """课程列表响应。"""

    items: list[CustomCurriculumSummary] = Field(default_factory=list)
    total: int = 0


class CustomQuizRequest(BaseModel):
    """提交当天小测作答。"""

    answers: str = Field(..., min_length=1, description="小测作答正文，至少 3 题")
    user_id: str = Field(default="default")


class CustomPracticeRequest(BaseModel):
    """提交当天练习文本（替代 Agent 课的仓库验收）。"""

    content: str = Field(..., min_length=1, description="练习正文，strip 后至少 10 字")
    user_id: str = Field(default="default")


class CustomAdvanceRequest(BaseModel):
    """翻页请求。未过门槛返回 409，不改 ``current_day``。"""

    user_id: str = Field(default="default")
