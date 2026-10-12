"""
错题本 API：提供错题的增删改查接口

★ 越权防护（CHG-010 / 方案 L8、L9）：
本文件此前是本项目**最大的水平越权面**——
- `list_questions` 根本没把 `user_id` 传进 repository，所有用户共享一份错题列表；
- `get/update/delete` 只按数字主键查询，任何登录用户都能读改删他人错题。

现在：所有查询都带属主条件，他人资源一律返回 **404**（而非 403）——
避免通过状态码差异泄漏「该 ID 是否存在」。
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.usage_context import QuotaExceededError, UsageAccountingError, usage_scope
from app.models.user import User
from app.repositories.ai_learning_repository import today_iso
from app.repositories.wrong_question_repository import WrongQuestionRepository
from app.schemas.review_schema import (
    WrongQuestionCreate,
    WrongQuestionUpdate,
    WrongQuestionResponse,
    WrongQuestionListResponse,
    ReviewAnalyzeRequest,
    ReviewAnalyzeResponse,
)
from app.services.review_service import review_service
from app.services.string_field_validation import StringFieldValidationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/review", tags=["review"])


@router.get("/questions", response_model=WrongQuestionListResponse)
async def list_questions(
    module: str | None = Query(default=None, description="按模块筛选"),
    mastery_level: int | None = Query(default=None, ge=0, le=2, description="按掌握状态筛选"),
    due: int = Query(default=0, ge=0, le=1, description="1=只返回已到复习日的学习错题"),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页数量"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WrongQuestionListResponse:
    """获取**当前用户**的错题列表（分页，支持筛选）。"""
    repo = WrongQuestionRepository(db)
    if due == 1:
        items, total = review_service.list_due_wrong(
            db,
            user.id,
            today_iso(),
            page=page,
            page_size=page_size,
            module=module,
            mastery_level=mastery_level,
        )
    else:
        items, total = repo.get_list(
            user_id=user.id,
            module=module,
            mastery_level=mastery_level,
            page=page,
            page_size=page_size,
        )
    return WrongQuestionListResponse(
        items=[WrongQuestionResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/questions/{question_id}", response_model=WrongQuestionResponse)
async def get_question(
    question_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WrongQuestionResponse:
    """获取单条错题详情（仅限本人）。"""
    repo = WrongQuestionRepository(db)
    record = repo.get_by_id(question_id, user.id)
    if not record:
        raise HTTPException(status_code=404, detail="错题记录不存在")
    return WrongQuestionResponse.model_validate(record)


@router.post("/questions", response_model=WrongQuestionResponse, status_code=201)
async def create_question(
    data: WrongQuestionCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WrongQuestionResponse:
    """
    创建错题记录。

    ★ `user_id` 由服务端强制写入当前用户，请求体不接受该字段——
    否则调用方可把错题写进他人空间。
    """
    repo = WrongQuestionRepository(db)
    payload = data.model_dump()
    payload["user_id"] = user.id  # 服务端强制赋值，覆盖任何外部输入
    record = repo.create(payload)
    return WrongQuestionResponse.model_validate(record)


@router.put("/questions/{question_id}", response_model=WrongQuestionResponse)
async def update_question(
    question_id: int,
    data: WrongQuestionUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WrongQuestionResponse:
    """更新错题记录（仅限本人，他人资源 404）。"""
    repo = WrongQuestionRepository(db)
    # 只更新非 None 字段
    update_data = {k: v for k, v in data.model_dump().items() if v is not None}
    # 防止通过请求体把记录「过户」给他人
    update_data.pop("user_id", None)
    record = repo.update(question_id, update_data, user.id)
    if not record:
        raise HTTPException(status_code=404, detail="错题记录不存在")
    return WrongQuestionResponse.model_validate(record)


@router.delete("/questions/{question_id}", status_code=204)
async def delete_question(
    question_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """删除错题记录（仅限本人，他人资源 404）。"""
    repo = WrongQuestionRepository(db)
    if not repo.delete(question_id, user.id):
        raise HTTPException(status_code=404, detail="错题记录不存在")


@router.post("/analyze", response_model=ReviewAnalyzeResponse)
async def analyze_question(
    request: ReviewAnalyzeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewAnalyzeResponse:
    """
    AI 错题分析：接收单道错题数据，调用 LLM 进行结构化复盘，
    返回分析结果并自动保存到**当前用户**的错题本。

    ★ 此前未把 user_id 传给 service，导致分析结果全部写入 `default` 用户（L9）。
    """
    try:
        with usage_scope(user.id, "analyze"):
            review_result = review_service.analyze(
                db=db,
                user_id=user.id,
                question=request.question,
                user_answer=request.user_answer,
                correct_answer=request.correct_answer,
                module=request.module,
                user_profile=request.user_profile or None,
                recent_performance=request.recent_performance or None,
            )

        if "error" in review_result:
            raise HTTPException(status_code=502, detail=review_result["error"])

        return ReviewAnalyzeResponse(
            review_summary=review_result.get("review_summary", ""),
            items=review_result.get("items", []),
            next_review_actions=review_result.get("next_review_actions", []),
        )

    except HTTPException:
        raise
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except StringFieldValidationError as e:
        raise HTTPException(status_code=502, detail="生成内容校验失败：" + str(e)) from e
    except SQLAlchemyError:
        db.rollback()
        logger.error("错题分析数据库写入失败")
        raise HTTPException(status_code=503, detail="数据库暂时不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("AI 错题分析失败: %s", e)
        raise HTTPException(status_code=500, detail="分析失败，请稍后重试")
