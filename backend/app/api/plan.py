"""
学习计划 API：生成（接真实 LLM 并落库）与查询
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.plan_schema import (
    PlanGenerateRequest,
    PlanGenerateResponse,
    StudyPlanListResponse,
    StudyPlanResponse,
)
from app.services.llm_service import LLMError
from app.services.plan_service import plan_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/plan", tags=["plan"])


@router.post("/generate", response_model=PlanGenerateResponse)
async def generate_plan(
    request: PlanGenerateRequest,
    db: Session = Depends(get_db),
) -> PlanGenerateResponse:
    """生成学习计划并落库。

    信息不全时，模型会按 Prompt 规则只问一个最关键的问题 —— 这次输出**仍然保存**，
    第一期用 ``plan_text`` 原文即可，不强制加 status 字段。
    """
    try:
        result = plan_service.generate_plan(db, request.user_id, request)
    except LLMError as exc:
        logger.error("生成计划失败（%s）：%s", exc.status_code, exc.detail or exc.public_message)
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
    except Exception as e:
        logger.exception("生成学习计划失败: %s", e)
        raise HTTPException(status_code=500, detail="生成计划失败，请查看后端日志。")

    return PlanGenerateResponse(**result)


@router.get("/list", response_model=StudyPlanListResponse)
async def list_plans(
    user_id: str = Query(default="default", description="用户标识"),
    limit: int = Query(default=20, ge=1, le=100, description="最多返回条数"),
    db: Session = Depends(get_db),
) -> StudyPlanListResponse:
    """按用户列出学习计划（最新的在前）。"""
    rows = plan_service.get_recent_plans(db, user_id, limit=limit)
    items = [StudyPlanResponse(**row) for row in rows]
    return StudyPlanListResponse(items=items, total=len(items))
