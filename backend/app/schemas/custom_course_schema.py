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
    # ⚠️ le 与 custom_course_constants 的 MAX_TARGET_DAYS 保持一致（常量无法内联进 Field）；
    # 该上限只约束用户显式填写的天数，模型自选上限另见 MAX_DAYS。
    target_days: int | None = Field(default=None, ge=3, le=30)
    daily_minutes: int | None = Field(default=None, ge=10, le=480)
    # 选填自由文本：课程描述 / 自我身份。
    # ⚠️ max_length 与 custom_course_constants 的 DESCRIPTION_MAX_LEN /
    # LEARNER_IDENTITY_MAX_LEN 保持一致（常量无法内联进 Field）。
    description: str | None = Field(default=None, max_length=500)
    learner_identity: str | None = Field(default=None, max_length=500)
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


class RecallCompleteRequest(BaseModel):
    """记一笔已掌握点的复习结果。身份只来自登录态，请求体不含 user_id。"""

    remembered: bool
