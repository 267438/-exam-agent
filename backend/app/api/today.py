"""
首页「今日待办」API（CHG-037）

★ 只读约束：本端点必须用**裸** ``get_current_user``，
   **不得**挂 ``api/ai_learning.py`` 的 ``ensure_seeded``——后者会为新用户播种
   Day1 复习行（写 ``ai_learning_progress`` / ``ai_learning_review`` /
   ``users.seeded_at``），把「看一眼首页」变成写操作，违反 AGENTS.md 第 15 条
   「GET 接口只读；付费生成只走显式 POST + 后台任务」。

不用 ``ensure_seeded`` 的后果是可接受的：新用户首访首页看到
「开始学习 Day 1（可学习）」、到期复习为 0——这正是正确答案（播种的复习卡
到期日是明天）。首页既有的 ``/api/ai-learning/*`` 请求仍会完成播种。
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.today_schema import TodayResponse
from app.services.today_service import today_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/today", tags=["today"])


@router.get("", response_model=TodayResponse)
async def get_today(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TodayResponse:
    """
    聚合「今天该做什么」：到期复习 + 平台课当前天 + 自定义课程当前讲。

    ★ 纯只读：不写库、不调 LLM、不触发任何生成。
    """
    try:
        return TodayResponse(**today_service.get_today(db, user.id))
    except Exception as e:  # noqa: BLE001
        logger.exception("获取今日待办失败: %s", e)
        raise HTTPException(status_code=500, detail="获取今日待办失败，请稍后重试")
