"""
用户档案 Schema
"""

from pydantic import BaseModel, Field


class UserProfile(BaseModel):
    """用户档案。"""
    name: str = Field(default="胡小冬", description="用户姓名")
    target_exam: str = Field(default="", description="目标考试类型")
    target_region: str = Field(default="", description="目标地区/岗位方向")
    current_stage: str = Field(default="", description="当前备考阶段")
    daily_study_hours: float = Field(default=0, description="每日可学习时长")
    weak_modules: list[str] = Field(default_factory=list, description="薄弱模块")
    exam_countdown_days: int = Field(default=0, description="距考试天数")


class UserProfileUpdate(UserProfile):
    """PUT /api/profile 的请求体：在档案字段之上允许指定 user_id。"""
    user_id: str = Field(default="default", description="用户标识，一期固定 default")
