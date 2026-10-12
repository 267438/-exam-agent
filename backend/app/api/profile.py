"""
用户画像 API：提供画像的查询和手动更新接口

★ CHG-010（方案 L4）：已移除 `user_id` 查询参数。
该参数允许任意调用方读取/覆盖他人画像（水平越权），
用户身份现在只能来自已认证会话。
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.profile_schema import ProfileUpdate, ProfileResponse
from app.services.profile_service import profile_service
from app.services.string_field_validation import StringFieldValidationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("/", response_model=ProfileResponse | None)
async def get_profile(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse | None:
    """获取**当前用户**的画像。"""
    record = profile_service.get_profile(db, user.id)
    if record is None:
        return None
    return ProfileResponse.model_validate(record)


@router.put("/", response_model=ProfileResponse)
async def update_profile(
    data: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """
    手动更新**当前用户**的画像（非 LLM 驱动，前端可直接传入字段更新）。
    """
    try:
        update_data = {k: v for k, v in data.model_dump().items() if v is not None}
        record = profile_service.save_profile(db, user.id, update_data)
        return ProfileResponse.model_validate(record)
    except StringFieldValidationError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        logger.exception("更新画像失败: %s", e)
        raise HTTPException(status_code=500, detail="更新画像失败，请稍后重试")
