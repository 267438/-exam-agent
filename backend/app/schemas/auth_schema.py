"""
认证相关数据模型（CHG-010）
"""

import re

from pydantic import BaseModel, Field, field_validator

# 用户名规则：它同时是数据库主键、URL 片段与令牌 sub，因此必须限制字符集。
# 不允许以下划线开头，以避免与内部哨兵值 `__public__` 冲突（见方案决策 B）。
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$")
MIN_PASSWORD_LENGTH = 8


class RegisterRequest(BaseModel):
    """注册请求。"""

    username: str = Field(..., min_length=3, max_length=32, description="用户名（同时是主键）")
    password: str = Field(..., min_length=MIN_PASSWORD_LENGTH, max_length=128, description="密码")
    display_name: str = Field(default="", max_length=50, description="展示名")

    @field_validator("username")
    @classmethod
    def _check_username(cls, value: str) -> str:
        value = (value or "").strip()
        if not USERNAME_PATTERN.match(value):
            raise ValueError("用户名只能由字母、数字、下划线、连字符组成（3-32 位，且不能以下划线开头）")
        return value

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        if len(value) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"密码长度至少 {MIN_PASSWORD_LENGTH} 位")
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("密码需同时包含字母与数字")
        return value


class LoginRequest(BaseModel):
    """登录请求。"""

    username: str = Field(..., min_length=1, max_length=32)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    """用户信息响应（★ 只暴露必要字段，绝不含 password_hash）。"""

    id: str
    display_name: str = ""
    is_platform_admin: bool = False
    monthly_token_quota: int | None = None
    token_used_month: int = 0
    token_remaining: int | None = None
    usage_month: str = ""

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    """登录/注册成功响应。"""

    token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="有效期秒数")
    user: UserResponse


class LogoutResponse(BaseModel):
    """登出响应。

    说明：令牌是无状态的，服务端无法真正吊销；本接口仅作语义占位，
    实际由前端 BFF 删除 httpOnly Cookie。
    """

    ok: bool = True
    detail: str = "已登出（令牌无状态，客户端已清除凭证）"
