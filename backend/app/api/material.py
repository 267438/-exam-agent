"""
资料总结 API：提供资料总结相关接口（骨架）

★ CHG-010：本模块当前是空壳，但仍在鉴权范围内——
避免出现「未登录也能访问」的例外路径，将来实现时不会漏加鉴权。
"""

import logging

from fastapi import APIRouter, Depends

from app.core.deps import get_current_user
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/material", tags=["material"])


@router.post("/summarize")
async def summarize_material(user: User = Depends(get_current_user)) -> dict:
    """资料总结（骨架，待实现）。"""
    return {"message": "资料总结功能开发中，敬请期待。"}
