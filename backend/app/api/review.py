"""
错题复盘 API：分析（接真实 LLM 并落库）与查询
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.review_schema import (
    ReviewAnalyzeRequest,
    ReviewAnalyzeResponse,
    WrongQuestionListResponse,
    WrongQuestionResponse,
)
from app.services.llm_service import LLMError
from app.services.review_service import review_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/review", tags=["review"])


@router.post("/analyze", response_model=ReviewAnalyzeResponse)
async def analyze_review(
    request: ReviewAnalyzeRequest,
    db: Session = Depends(get_db),
) -> ReviewAnalyzeResponse:
    """分析错题并落库。

    错因从分析文本的 ``【错误原因】`` 一节抽取；抽不到就存 ``"未分类"``，
    第一期不上 JSON mode，宁可粗糙也不猜。
    """
    try:
        result = review_service.analyze(db, request.user_id, request)
    except LLMError as exc:
        logger.error("错题分析失败（%s）：%s", exc.status_code, exc.detail or exc.public_message)
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
    except Exception as e:
        logger.exception("错题分析失败: %s", e)
        raise HTTPException(status_code=500, detail="错题分析失败，请查看后端日志。")

    return ReviewAnalyzeResponse(**result)


@router.get("/list", response_model=WrongQuestionListResponse)
async def list_reviews(
    user_id: str = Query(default="default", description="用户标识"),
    limit: int = Query(default=20, ge=1, le=100, description="最多返回条数"),
    db: Session = Depends(get_db),
) -> WrongQuestionListResponse:
    """按用户列出错题记录（最新的在前）。"""
    rows = review_service.get_recent_reviews(db, user_id, limit=limit)
    items = [WrongQuestionResponse(**row) for row in rows]
    return WrongQuestionListResponse(items=items, total=len(items))
