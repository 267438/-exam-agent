"""
用户画像 Schema：画像的请求/响应数据模型，对齐 Prompt 模板 profile_update 字段
"""

from datetime import datetime

from pydantic import BaseModel, Field


class ProfileUpdate(BaseModel):
    """LLM 返回的画像更新数据（对齐 Prompt 模板输出）。"""
    target_exam: str | None = Field(default=None, description="目标考试类型，如国考、省考、事业单位")
    target_region: str | None = Field(default=None, description="目标地区/岗位方向")
    exam_date: str | None = Field(default=None, description="考试日期 YYYY-MM-DD，未知为 null")
    days_to_exam: int | None = Field(default=None, description="距考试天数，未知为 null")
    daily_available_minutes: int | None = Field(default=None, description="每日可学习分钟数，未知为 null")
    current_stage: str = Field(default="未知", description="备考阶段：基础学习/专项强化/套题冲刺/考前回顾/未知")
    strengths: list[str] = Field(default_factory=list, description="优势模块列表")
    weaknesses: list[str] = Field(default_factory=list, description="薄弱模块列表")
    high_frequency_error_reasons: list[str] = Field(default_factory=list, description="高频错因列表")
    study_rhythm: str = Field(default="未知", description="学习节奏描述")
    risk_flags: list[str] = Field(default_factory=list, description="风险提醒列表")


class ProfileResponse(BaseModel):
    """用户画像响应（含 ID 和时间戳）。"""
    id: int
    user_id: str
    target_exam: str
    target_region: str
    exam_date: str | None
    days_to_exam: int | None
    daily_available_minutes: int | None
    current_stage: str
    strengths: list
    weaknesses: list
    high_frequency_error_reasons: list
    study_rhythm: str
    risk_flags: list
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
