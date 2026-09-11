"""
聊天相关数据模型
"""

from enum import Enum
from pydantic import BaseModel, Field


class ModuleType(str, Enum):
    """对话模块类型枚举。"""
    GENERAL = "通用"
    PRACTICE = "行测"
    ESSAY = "申论"
    REVIEW = "错题复盘"
    PLANNING = "学习计划"
    MATERIAL = "资料总结"
    CUSTOM = "自定义课程"


class StageType(str, Enum):
    """备考阶段枚举。"""
    BASIC = "基础学习"
    INTENSIVE = "强化刷题"
    SPRINT = "冲刺模考"
    ESSAY_FOCUS = "申论专项"


class ChatMessage(BaseModel):
    """聊天消息结构。"""
    role: str = Field(..., description="消息角色: user / assistant")
    content: str = Field(..., description="消息内容")


class ChatRequest(BaseModel):
    """聊天请求体。"""
    module: ModuleType = Field(default=ModuleType.GENERAL, description="对话模块")
    stage: StageType | None = Field(default=None, description="备考阶段")
    message: str = Field(..., min_length=1, description="用户输入")
    history: list[ChatMessage] = Field(default_factory=list, description="历史消息")
    user_id: str = Field(default="default", description="用户标识，用于读取持久化档案")


class ChatResponse(BaseModel):
    """聊天响应体。"""
    reply: str = Field(..., description="助手回复")
    module: str = Field(..., description="当前模块")
