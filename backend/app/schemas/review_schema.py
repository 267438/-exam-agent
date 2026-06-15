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


class ReviewAnalyzeResponse(BaseModel):
    """错题分析响应。"""
    analysis: str = Field(..., description="分析结果")
