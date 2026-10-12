"""管理员用户与额度 API 的请求/响应模型（CHG-033）。"""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.auth_schema import MIN_PASSWORD_LENGTH, RegisterRequest


class AdminUserCreateRequest(RegisterRequest):
    """代开账号：校验规则与自助注册相同，可同时指定月额度。"""

    monthly_token_quota: int | None = Field(
        default=None, ge=0, description="月额度；缺省 100 万。不可为不限量"
    )


class AdminUserPatchRequest(BaseModel):
    """改额度 / 停用 / 展示名 / 重置密码。不能改 is_platform_admin。"""

    display_name: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None
    monthly_token_quota: int | None = Field(default=None, ge=0)
    password: str | None = Field(default=None, min_length=MIN_PASSWORD_LENGTH, max_length=128)

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str | None) -> str | None:
        if value is None:
            return value
        import re

        if len(value) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"密码长度至少 {MIN_PASSWORD_LENGTH} 位")
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("密码需同时包含字母与数字")
        return value


class AdminUserItem(BaseModel):
    """管理端用户列表项。"""

    id: str
    display_name: str = ""
    is_active: bool = True
    is_platform_admin: bool = False
    monthly_token_quota: int | None = None
    token_used_month: int = 0
    token_remaining: int | None = None
    usage_month: str = ""
    last_login_at: datetime | None = None
    created_at: datetime | None = None


class AdminUserListResponse(BaseModel):
    """用户列表。"""

    items: list[AdminUserItem]
    total: int


class UsageEventItem(BaseModel):
    """一条用量流水。"""

    id: int
    created_at: datetime | None = None
    model: str = ""
    purpose: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class UsageEventListResponse(BaseModel):
    """某用户近期用量。"""

    items: list[UsageEventItem]
    total: int
