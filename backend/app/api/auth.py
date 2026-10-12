"""
认证 API：注册 / 登录 / 当前用户 / 登出（CHG-010）

端点分工约定：
- 本文件是唯一允许「无鉴权」的业务路由（register / login）。
- 其余全部业务路由都必须 `Depends(get_current_user)`。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_client_ip, get_current_user
from app.models.user import User
from app.schemas.auth_schema import (
    LoginRequest,
    LogoutResponse,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth_service import AuthError, auth_service
from app.services.login_throttle import login_throttle
from app.services.usage_service import usage_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_user_response(db: Session, user: User) -> UserResponse:
    """组装对外用户信息（含本月额度快照）。"""
    snap = usage_service.snapshot(db, user)
    return UserResponse(
        id=user.id,
        display_name=user.display_name,
        is_platform_admin=user.is_platform_admin,
        **snap,
    )


def _to_token_response(db: Session, user: User, token: str) -> TokenResponse:
    """组装登录/注册响应。"""
    return TokenResponse(
        token=token,
        token_type="bearer",
        expires_in=auth_service.token_ttl_seconds(),
        user=_to_user_response(db, user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(request: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """注册新用户。是否开放由 `REGISTRATION_OPEN` 控制。"""
    try:
        user, token = auth_service.register(
            db=db,
            username=request.username,
            password=request.password,
            display_name=request.display_name,
        )
    except AuthError as e:
        code = status.HTTP_403_FORBIDDEN if e.code == "registration_closed" else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail=e.message)
    except Exception as e:  # noqa: BLE001
        logger.exception("注册失败: %s", e)
        raise HTTPException(status_code=500, detail="注册失败，请稍后重试")

    return _to_token_response(db, user, token)


@router.post("/login", response_model=TokenResponse)
async def login(
    request: LoginRequest,
    http_request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    登录。

    带失败限流：同一 (用户名, IP) 在窗口内失败达阈值后锁定，返回 429。
    这样既能防爆破，也能避免 PBKDF2 高迭代数被用来打满 CPU。
    """
    client_ip = get_client_ip(http_request)

    locked = login_throttle.check(request.username, client_ip)
    if locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"登录尝试过于频繁，请 {locked} 秒后再试",
            headers={"Retry-After": str(locked)},
        )

    try:
        user, token = auth_service.login(db=db, username=request.username, password=request.password)
    except AuthError as e:
        lock_seconds = login_throttle.record_failure(request.username, client_ip)
        code = status.HTTP_403_FORBIDDEN if e.code == "account_disabled" else status.HTTP_401_UNAUTHORIZED
        headers = {"WWW-Authenticate": "Bearer"} if code == 401 else None
        if lock_seconds:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"失败次数过多，账号已临时锁定 {lock_seconds} 秒",
                headers={"Retry-After": str(lock_seconds)},
            )
        raise HTTPException(status_code=code, detail=e.message, headers=headers)

    login_throttle.reset(request.username, client_ip)
    return _to_token_response(db, user, token)


@router.get("/me", response_model=UserResponse)
async def me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    """获取当前登录用户信息（含本月额度）。"""
    return _to_user_response(db, user)


@router.post("/logout", response_model=LogoutResponse)
async def logout(user: User = Depends(get_current_user)) -> LogoutResponse:
    """
    登出。

    令牌是无状态的，服务端不做（也无法做）吊销——真正的登出动作是
    前端 BFF 删除 httpOnly Cookie。本端点存在是为了给前端一个明确的语义出口，
    并在服务端留下审计记录。
    """
    logger.info("用户登出：%s", user.id)
    return LogoutResponse()


@router.get("/config")
async def auth_config() -> dict:
    """公开的认证配置（供前端决定是否显示注册入口）。"""
    return {
        "registration_open": settings.registration_open,
        "min_password_length": 8,
    }
