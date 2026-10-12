"""
API 依赖：当前用户解析（CHG-010）

★ 本模块的 `get_current_user` 是全项目**唯一**能决定「当前用户是谁」的地方。
任何接口都不得从请求参数、请求体或默认值推断用户身份——这正是本次要根除的越权根因。
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.security import verify_token

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """
    从 ``Authorization: Bearer <token>`` 解析当前用户。

    失败一律 401，**绝不回落到任何默认用户**（如 "default"）。
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录",
            headers=_UNAUTHORIZED_HEADERS,
        )

    token = authorization.split(" ", 1)[1].strip()
    payload = verify_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录已失效，请重新登录",
            headers=_UNAUTHORIZED_HEADERS,
        )

    user = UserRepository(db).get_by_id(payload.get("sub"))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号不存在",
            headers=_UNAUTHORIZED_HEADERS,
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="账号已停用",
        )
    return user


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    """当前用户必须是平台管理员，否则 403。"""
    if not user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    return user


def get_current_user_optional(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    """可选鉴权：未登录返回 None（仅用于确实允许匿名的场景）。"""
    if not authorization:
        return None
    try:
        return get_current_user(authorization=authorization, db=db)
    except HTTPException:
        return None


def get_client_ip(request: Request) -> str:
    """
    取客户端 IP（用于登录限流）。

    注意：X-Forwarded-For 可被伪造，因此本函数只用于**限流计数**这类
    降低风险场景，绝不用于鉴权判断。
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
