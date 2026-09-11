"""
学习计划 Schema：计划的请求/响应数据模型，对齐 Prompt 模板输出结构
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class WrongQuestionInput(BaseModel):
    """传入 LLM 的错题数据。"""
    id: int | None = Field(default=None, description="错题 ID")
    question: str = Field(..., description="题目内容")
    user_answer: str = Field(default="", description="用户答案")
    correct_answer: str = Field(default="", description="正确答案")
    module: str = Field(default="未知", description="所属模块")


class PlanGenerateRequest(BaseModel):
    """生成学习计划/画像/复盘的统一请求体（对齐 Prompt 模板输入变量）。"""
    current_date: str = Field(default="", description="当前日期 YYYY-MM-DD")
    user_profile: dict = Field(default_factory=dict, description="已有用户画像 JSON，无则传 {}")
    exam_goal: dict = Field(default_factory=dict, description="备考目标：target_score / target_position 等")
    recent_performance: dict = Field(default_factory=dict, description="近期表现：mock_scores / accuracy_by_module 等")
    wrong_questions: list[WrongQuestionInput] = Field(default_factory=list, description="错题列表，无则传 []")
    user_request: str = Field(..., min_length=1, description="用户本次自然语言请求")


class PlanGenerateResponse(BaseModel):
    """
    LLM 返回的完整 JSON 结构（对齐 Prompt 模板输出）。
    包含画像更新、学习计划、错题复盘、执行指引、追问问题等。
    """
    profile_update: dict = Field(default_factory=dict, description="画像更新数据")
    assumptions: list[str] = Field(default_factory=list, description="假设说明")
    study_plan: dict = Field(default_factory=dict, description="学习计划（today / seven_day_plan / module_allocation / checkpoints）")
    wrong_question_review: dict = Field(default_factory=dict, description="错题复盘（review_summary / items / next_review_actions）")
    daily_execution: dict = Field(default_factory=dict, description="每日执行指引")
    memory_updates: dict = Field(default_factory=dict, description="记忆更新建议")
    follow_up_question: str = Field(default="", description="追问问题")


class StudyPlanResponse(BaseModel):
    """学习计划 DB 记录响应。"""
    id: int
    user_id: str
    plan_goal: str
    today: dict
    seven_day_plan: list
    module_allocation: list
    checkpoints: list
    assumptions: list
    daily_execution: dict
    follow_up_question: str
    created_at: datetime

    class Config:
        from_attributes = True


class StudyPlanListResponse(BaseModel):
    """学习计划列表响应。"""
    items: list[StudyPlanResponse]
    total: int
