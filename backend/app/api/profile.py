"""
用户档案 API：读写持久化的学习者档案。

- ``PUT  /api/profile``  写入/更新档案（幂等）
- ``GET  /api/profile``  读取档案，未建档返回 ``null``

档案会在聊天时被注入 system prompt（见 ``services/prompt_service.py``）。
"""

import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.profile_schema import UserProfile, UserProfileUpdate
from app.services.profile_service import profile_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.put("", response_model=UserProfile)
async def upsert_profile(
    payload: UserProfileUpdate,
    user_id: str | None = Query(default=None, description="用户标识，缺省用请求体里的 user_id"),
    db: Session = Depends(get_db),
) -> UserProfile:
    """写入或更新用户档案。"""
    uid = user_id or payload.user_id or "default"
    profile = profile_service.save_profile(db, uid, payload)
    logger.info("已保存用户档案：user_id=%s", uid)
    return profile


@router.get("", response_model=UserProfile | None)
async def get_profile(
    user_id: str = Query(default="default", description="用户标识"),
    db: Session = Depends(get_db),
) -> UserProfile | None:
    """读取用户档案；未建档时返回 ``null``（而不是编一份默认档案）。"""
    return profile_service.get_profile(db, user_id)
