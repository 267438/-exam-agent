"""
错题复盘 Schema
"""

from pydantic import BaseModel, Field


class ReviewAnalyzeRequest(BaseModel):
    """错题分析请求。"""
    question: str = Field(..., description="题目内容")
    user_answer: str = Field(default="", description="用户答案")
    correct_answer: str = Field(default="", description="正确答案")
    module: str = Field(default="通用", description="所属模块")
    user_id: str = Field(default="default", description="用户标识")


class ReviewAnalyzeResponse(BaseModel):
    """错题分析响应。"""
    analysis: str = Field(..., description="分析结果")
    error_type: str = Field(default="未分类", description="从分析文本中抽取的错误原因")
    question_id: int | None = Field(default=None, description="落库后的错题 ID")


class WrongQuestionResponse(BaseModel):
    """单条错题记录。"""
    id: int
    user_id: str
    question: str
    user_answer: str
    correct_answer: str
    module: str
    error_type: str
    analysis: str
    created_at: str


class WrongQuestionListResponse(BaseModel):
    """错题列表响应。"""
    items: list[WrongQuestionResponse]
    total: int
