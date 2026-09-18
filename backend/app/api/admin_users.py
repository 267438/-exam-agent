"""
管理员：用户列表 / 代开账号 / 改额度与停用 / 用量明细（CHG-033）。

两级硬编码角色：``get_current_admin`` 检查 ``is_platform_admin``。
本路由**不能**把别人设成管理员——提权只走 CLI。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_admin
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.admin_schema import (
    AdminUserCreateRequest,
    AdminUserItem,
    AdminUserListResponse,
    AdminUserPatchRequest,
    UsageEventItem,
    UsageEventListResponse,
)
from app.services.auth_service import AuthError, auth_service
from app.services.security import hash_password
from app.services.usage_service import is_unlimited, usage_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/users", tags=["admin"])


def _to_item(db: Session, user: User) -> AdminUserItem:
    """把用户行加上额度快照。"""
    snap = usage_service.snapshot(db, user)
    return AdminUserItem(
        id=user.id,
        display_name=user.display_name,
        is_active=user.is_active,
        is_platform_admin=user.is_platform_admin,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        **snap,
    )


@router.get("", response_model=AdminUserListResponse)
def list_users(
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminUserListResponse:
    """全部账号及本月额度。"""
    del admin
    items = [_to_item(db, u) for u in UserRepository(db).list_all()]
    return AdminUserListResponse(items=items, total=len(items))


@router.post("", response_model=AdminUserItem, status_code=status.HTTP_201_CREATED)
def create_user(
    request: AdminUserCreateRequest,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminUserItem:
    """代开普通账号（忽略自助注册开关）。"""
    try:
        user = auth_service.create_by_admin(
            db=db,
            username=request.username,
            password=request.password,
            display_name=request.display_name,
            monthly_token_quota=request.monthly_token_quota,
        )
    except AuthError as e:
        code = (
            status.HTTP_409_CONFLICT
            if e.code == "username_taken"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=e.message) from e
    logger.info("管理员 %s 开通账号 %s", admin.id, user.id)
    return _to_item(db, user)


@router.patch("/{user_id}", response_model=AdminUserItem)
def patch_user(
    user_id: str,
    request: AdminUserPatchRequest,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminUserItem:
    """改展示名 / 启用状态 / 月额度 / 密码。不能改管理员标记。"""
    repo = UserRepository(db)
    user = repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="账号不存在")

    if request.is_active is False and user.id == admin.id:
        raise HTTPException(status_code=400, detail="不能停用自己的账号")

    if request.monthly_token_quota is not None and is_unlimited(user):
        raise HTTPException(status_code=400, detail="管理员不限量，无需设置额度")

    if request.display_name is not None:
        user.display_name = request.display_name
    if request.is_active is not None:
        user.is_active = request.is_active
    if request.monthly_token_quota is not None:
        user.monthly_token_quota = request.monthly_token_quota
    if request.password is not None:
        user.password_hash = hash_password(request.password)

    repo.save(user)
    logger.info("管理员 %s 更新账号 %s", admin.id, user.id)
    return _to_item(db, user)


@router.get("/{user_id}/usage", response_model=UsageEventListResponse)
def list_user_usage(
    user_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> UsageEventListResponse:
    """某用户近期 LLM 用量流水。"""
    del admin
    repo = UserRepository(db)
    if repo.get_by_id(user_id) is None:
        raise HTTPException(status_code=404, detail="账号不存在")
    events = usage_service.list_events(db, user_id, limit=limit)
    return UsageEventListResponse(
        items=[
            UsageEventItem(
                id=e.id,
                created_at=e.created_at,
                model=e.model,
                purpose=e.purpose,
                prompt_tokens=e.prompt_tokens,
                completion_tokens=e.completion_tokens,
                total_tokens=e.total_tokens,
            )
            for e in events
        ],
        total=len(events),
    )
