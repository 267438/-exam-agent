"""
学习计划 Schema
"""

from pydantic import BaseModel, Field


class PlanGenerateRequest(BaseModel):
    """生成学习计划请求。"""
    target_exam: str = Field(..., description="目标考试类型")
    current_stage: str = Field(default="", description="当前备考阶段")
    daily_study_hours: float = Field(default=0, description="每日可学习时长")
    weak_modules: list[str] = Field(default_factory=list, description="薄弱模块")


class PlanGenerateResponse(BaseModel):
    """生成学习计划响应。"""
    plan_text: str = Field(..., description="计划内容")
