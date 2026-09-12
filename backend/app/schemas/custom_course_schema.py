"""
自定义课程请求模型。

★ 请求体**不得**出现 ``user_id`` —— 身份只来自 ``get_current_user``（CHG-010）。
响应为 service 层手拼的 dict，无需额外的响应模型。
"""

from pydantic import BaseModel, Field


class MaterialIn(BaseModel):
    """一份创建时提交的资料（纯文本）。"""

    name: str = Field(..., min_length=1, max_length=200)
    text: str = Field(..., min_length=1)


class CourseCreateRequest(BaseModel):
    """创建课程请求。"""

    topic: str = Field(..., min_length=1, max_length=200)
    level: str | None = None
    target_days: int | None = Field(default=None, ge=3, le=14)
    daily_minutes: int | None = Field(default=None, ge=10, le=480)
    materials: list[MaterialIn] = Field(default_factory=list)


class QuizAnswerIn(BaseModel):
    """单题作答。"""

    question_index: int = Field(..., ge=1, le=3)
    answer: str = Field(default="")


class QuizSubmitRequest(BaseModel):
    """提交小测请求。"""

    answers: list[QuizAnswerIn] = Field(default_factory=list)


class AskRequest(BaseModel):
    """本课问答请求。"""

    question: str = Field(..., min_length=1)
