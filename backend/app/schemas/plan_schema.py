"""
学习计划 Schema
"""

from pydantic import BaseModel, Field


class PlanGenerateRequest(BaseModel):
    """生成学习计划请求。

    ``user_request`` 是学习者的原始诉求（如「帮我制定 7 天冲刺计划」）。
    缺省字段会用持久化档案补齐，两者都没有时由模型按 Prompt 规则只问一个最关键的问题。
    """
    target_exam: str = Field(default="", description="目标考试类型")
    current_stage: str = Field(default="", description="当前备考阶段")
    daily_study_hours: float = Field(default=0, description="每日可学习时长")
    weak_modules: list[str] = Field(default_factory=list, description="薄弱模块")
    user_request: str = Field(default="", description="学习者原始诉求（可选）")
    user_id: str = Field(default="default", description="用户标识")


class PlanGenerateResponse(BaseModel):
    """生成学习计划响应。"""
    plan_text: str = Field(..., description="计划内容")
    plan_id: int | None = Field(default=None, description="落库后的计划 ID")
    profile_used: bool = Field(default=False, description="本次生成是否读到了持久化档案")


class StudyPlanResponse(BaseModel):
    """单条学习计划。"""
    id: int
    user_id: str
    plan_text: str
    target_exam: str
    current_stage: str
    daily_study_hours: float
    weak_modules: list[str]
    created_at: str


class StudyPlanListResponse(BaseModel):
    """学习计划列表响应。"""
    items: list[StudyPlanResponse]
    total: int
