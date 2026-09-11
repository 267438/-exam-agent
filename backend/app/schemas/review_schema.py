"""
错题复盘 Schema：错题记录的请求/响应数据模型 + AI 分析请求/响应
"""

from datetime import datetime

from pydantic import BaseModel, Field


class WrongQuestionCreate(BaseModel):
    """创建错题请求。"""
    question: str = Field(..., min_length=1, description="题目内容")
    user_answer: str = Field(default="", description="用户答案")
    correct_answer: str = Field(default="", description="正确答案")
    module: str = Field(default="通用", description="所属模块")
    error_reason: str = Field(default="", description="错误原因")
    analysis: str = Field(default="", description="AI 分析结果")
    avoidance_tip: str = Field(default="", description="下次避免方法")
    correct_method: str = Field(default="", description="正确解题方法")
    knowledge_point: str = Field(default="", description="知识点")
    secondary_error_reasons: list[str] = Field(default_factory=list, description="次要错因")
    similar_training: dict = Field(default_factory=dict, description="同类训练建议")
    next_review_date: str | None = Field(default=None, description="下次复习日期 YYYY-MM-DD")


class WrongQuestionUpdate(BaseModel):
    """更新错题请求（所有字段可选）。"""
    question: str | None = None
    user_answer: str | None = None
    correct_answer: str | None = None
    module: str | None = None
    error_reason: str | None = None
    analysis: str | None = None
    avoidance_tip: str | None = None
    mastery_level: int | None = Field(default=None, ge=0, le=2, description="掌握状态：0=未掌握,1=已复习,2=已掌握")
    correct_method: str | None = None
    knowledge_point: str | None = None
    secondary_error_reasons: list[str] | None = None
    similar_training: dict | None = None
    next_review_date: str | None = None


class WrongQuestionResponse(BaseModel):
    """错题记录响应。"""
    id: int
    question: str
    user_answer: str
    correct_answer: str
    module: str
    error_reason: str
    analysis: str
    avoidance_tip: str
    mastery_level: int
    correct_method: str = ""
    knowledge_point: str = ""
    secondary_error_reasons: list[str] = []
    similar_training: dict = {}
    next_review_date: str | None = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class WrongQuestionListResponse(BaseModel):
    """错题列表响应（分页）。"""
    items: list[WrongQuestionResponse]
    total: int
    page: int
    page_size: int


class ReviewAnalyzeRequest(BaseModel):
    """错题 AI 分析请求：传入错题数据，调用 LLM 进行结构化复盘。"""
    question: str = Field(..., min_length=1, description="题目内容")
    user_answer: str = Field(default="", description="用户答案")
    correct_answer: str = Field(default="", description="正确答案")
    module: str = Field(default="未知", description="所属模块")
    # 可选上下文：用于辅助 LLM 分析
    user_profile: dict = Field(default_factory=dict, description="当前用户画像")
    recent_performance: dict = Field(default_factory=dict, description="近期表现")


class ReviewAnalyzeItem(BaseModel):
    """单条错题 AI 分析结果（对齐 Prompt 模板 wrong_question_review.items[]）。"""
    question_id: int | None = Field(default=None, description="错题 ID")
    module: str = Field(default="", description="所属模块")
    knowledge_point: str = Field(default="待补充", description="知识点")
    error_reason: str = Field(default="", description="主要错因（枚举）")
    secondary_error_reasons: list[str] = Field(default_factory=list, description="次要错因")
    analysis: str = Field(default="", description="分析说明")
    correct_method: str = Field(default="", description="正确解题方法")
    avoidance_tip: str = Field(default="", description="避免方法")
    similar_training: dict = Field(default_factory=dict, description="同类训练建议")
    mastery_level_suggestion: int = Field(default=0, ge=0, le=2, description="建议掌握状态：0/1/2")
    next_review_date: str | None = Field(default=None, description="建议下次复习日期")


class ReviewAnalyzeResponse(BaseModel):
    """错题 AI 分析响应（对齐 Prompt 模板 wrong_question_review）。"""
    review_summary: str = Field(default="", description="复盘总结")
    items: list[ReviewAnalyzeItem] = Field(default_factory=list, description="每条错题分析结果")
    next_review_actions: list[str] = Field(default_factory=list, description="后续复盘动作建议")
