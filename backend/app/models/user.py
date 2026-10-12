"""
用户模型：账号与登录凭据（CHG-010）

★ 主键策略（方案决策 A1）：`id` 就是**用户名**（String(50)）。
理由：与既有五张业务表的 `user_id` 列宽/语义完全一致，JWT 的 `sub` 可直接使用，
零映射层。代价是用户名不可修改（改名需级联更新全部业务表与私有 chunk）。

禁止改成 int 主键 + 到处 str(id) 的混合模型——那会让不可读的
`'default'` → `'1'` 这类状态进入数据库，且 SQLite 下 String/Integer 比较
会走隐式类型转换，易出隐蔽 bug。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model_base import Base


class User(Base):
    """用户账号表。"""

    __tablename__ = "users"

    # 主键 = 用户名（见模块 docstring 的决策 A1）
    id: Mapped[str] = mapped_column(String(50), primary_key=True, comment="用户名（同时是主键）")

    # 展示名，如「准备省考的小李」
    display_name: Mapped[str] = mapped_column(String(50), default="", comment="展示名")

    # 密码哈希：pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, comment="密码哈希")

    # 停用标记：停用而非删除，保留数据完整性
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")

    # 平台维护者：硬编码两级角色的管理员位（CHG-033）。API 不能改这一列。
    is_platform_admin: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否平台维护者"
    )

    # 每月 token 额度。NULL = 不限量（管理员）；普通用户默认 100 万。
    monthly_token_quota: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=1_000_000, comment="每月 token 额度；NULL 表示不限量"
    )
    # 本月已用（与 token_usage_month 配套；跨月由 usage_service 置 0）
    token_used_month: Mapped[int] = mapped_column(
        Integer, default=0, comment="本月已用 token"
    )
    token_usage_month: Mapped[str | None] = mapped_column(
        String(7), nullable=True, comment="用量所属月份 YYYY-MM（Asia/Shanghai）"
    )

    # ★ 非空表示「已为该用户播种过学习基线（进度 + 复习调度）」。
    # 用时间戳而非「查 progress 是否为空」判断，避免用户主动清空进度后被反复重置。
    seeded_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="学习基线播种时间"
    )

    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="最后登录时间"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
